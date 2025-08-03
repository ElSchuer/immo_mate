from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO, emit
import json
import os
import glob
import threading
import time
from datetime import datetime
import logging
from logging.handlers import RotatingFileHandler
import subprocess
import sys

# Import your existing ImmoMate class
from immo_mate import ImmoScoutWebManipulator

app = Flask(__name__)
app.config['SECRET_KEY'] = 'immomate_secret_key_2025'
socketio = SocketIO(app, cors_allowed_origins="*")

# Global variables for system state
immo_manipulator = None
monitoring_thread = None
is_monitoring = False
system_logs = []
telegram_messages = []
statistics = {
    'last_scan': None,
    'last_application': None,
    'scan_duration': 0,
    'total_scans': 0,
    'total_applications': 0,
    'uptime_start': datetime.now()
}

class WebLogger:
    """Custom logger that sends logs to both file and web interface"""
    
    def __init__(self):
        self.setup_logging()
    
    def setup_logging(self):
        # Create logs directory if it doesn't exist
        if not os.path.exists('logs'):
            os.makedirs('logs')
        
        # Setup file logging with UTF-8 encoding
        self.file_handler = RotatingFileHandler(
            'logs/immomate.log', 
            maxBytes=1024*1024, 
            backupCount=5,
            encoding='utf-8'
        )
        self.file_handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s'
        ))
        
        # Setup logger
        self.logger = logging.getLogger('ImmoMate')
        self.logger.setLevel(logging.INFO)
        self.logger.addHandler(self.file_handler)
        
        # Disable console output to avoid emoji encoding issues
        self.logger.propagate = False
    
    def log(self, level, message):
        # Add to system logs for web interface
        log_entry = {
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'level': level,
            'message': message
        }
        system_logs.append(log_entry)
        
        # Keep only last 1000 log entries
        if len(system_logs) > 1000:
            system_logs.pop(0)
        
        # Log to file
        if level == 'INFO':
            self.logger.info(message)
        elif level == 'ERROR':
            self.logger.error(message)
        elif level == 'WARNING':
            self.logger.warning(message)
        
        # Emit to web interface
        socketio.emit('new_log', log_entry)
    
    def info(self, message):
        self.log('INFO', message)
    
    def error(self, message):
        self.log('ERROR', message)
    
    def warning(self, message):
        self.log('WARNING', message)

# Initialize web logger
web_logger = WebLogger()

class WebTelegramLogger:
    """Logger for Telegram messages"""
    
    @staticmethod
    def log_telegram_message(message_type, content, status='sent', extra_data=None):
        telegram_entry = {
            'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'type': message_type,  # 'outgoing', 'incoming', 'test', 'setup', etc.
            'content': content,
            'status': status,  # 'sent', 'failed', 'delivered', 'read'
        }
        
        # Add extra data if provided (like message_id, user info, etc.)
        if extra_data:
            telegram_entry.update(extra_data)
        
        telegram_messages.append(telegram_entry)
        
        # Keep only last 500 messages
        if len(telegram_messages) > 500:
            telegram_messages.pop(0)
        
        # Emit to web interface
        socketio.emit('new_telegram_message', telegram_entry)

def load_applications_db():
    """Load the applications database"""
    try:
        with open('applications_db.json', 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        web_logger.error(f"Error loading applications database: {e}")
        return {}

def find_archived_listing(obid):
    """Find the most recent archived listing file for a given obid"""
    pattern = f'downloaded_listings/listing_{obid}_*.html'
    files = glob.glob(pattern)
    if files:
        # Return the most recent file based on filename (timestamp in filename)
        return max(files, key=os.path.getctime)
    return None

def has_archived_listing(obid):
    """Check if an archived listing exists for the given obid"""
    return find_archived_listing(obid) is not None

def save_applications_db(data):
    """Save the applications database"""
    try:
        with open('applications_db.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        web_logger.error(f"Error saving applications database: {e}")
        return False

def monitoring_worker():
    """Background worker for monitoring"""
    global is_monitoring, immo_manipulator, statistics
    
    while is_monitoring:
        try:
            start_time = time.time()
            web_logger.info("Starting monitoring cycle...")
            
            # Initialize manipulator if needed
            if not immo_manipulator:
                web_logger.info("Initializing ImmoScout manipulator...")
                immo_manipulator = ImmoScoutWebManipulator(remote_debugging_port=9222)
            
            # Store initial application count
            db_before = load_applications_db()
            apps_before = len(db_before.get('applied_listings', {}))
            
            # Perform monitoring cycle
            web_logger.info("Checking for new listings...")
            immo_manipulator.find_savedsearch_buttons()
            
            # Check for new applications
            db_after = load_applications_db()
            apps_after = len(db_after.get('applied_listings', {}))
            new_applications = apps_after - apps_before
            
            # Update statistics
            end_time = time.time()
            statistics['last_scan'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            statistics['scan_duration'] = round(end_time - start_time, 2)
            statistics['total_scans'] += 1
            statistics['total_applications'] = apps_after
            
            if new_applications > 0:
                statistics['last_application'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                web_logger.info(f"Found {new_applications} new applications in this cycle")
            
            web_logger.info(f"Monitoring cycle completed in {statistics['scan_duration']} seconds")
            
            # Emit statistics update
            socketio.emit('statistics_update', statistics)
            
            # Emit data refresh signal to update applications and other data
            socketio.emit('data_refresh', {
                'timestamp': datetime.now().isoformat(),
                'scan_completed': True,
                'new_applications': new_applications
            })
            
            # Wait for next cycle
            db = load_applications_db()
            interval = db.get('settings', {}).get('check_interval_minutes', 2) * 60
            time.sleep(interval)
            
        except Exception as e:
            web_logger.error(f"Error in monitoring cycle: {e}")
            # Emit error notification
            socketio.emit('monitoring_error', {
                'error': str(e),
                'timestamp': datetime.now().isoformat()
            })
            time.sleep(30)  # Wait 30 seconds before retrying

@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('index.html')

@app.route('/api/status')
def get_status():
    """Get current system status"""
    db = load_applications_db()
    return jsonify({
        'is_monitoring': is_monitoring,
        'settings': db.get('settings', {}),
        'statistics': statistics,
        'telegram_enabled': db.get('settings', {}).get('telegram', {}).get('enabled', False)
    })

@app.route('/api/logs')
def get_logs():
    """Get system logs"""
    return jsonify(system_logs[-100:])  # Return last 100 logs

@app.route('/api/telegram_messages')
def get_telegram_messages():
    """Get all Telegram messages including fetched from API"""
    try:
        # First, try to fetch latest messages from Telegram API
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        
        if telegram_settings.get('enabled'):
            bot_token = telegram_settings.get('bot_token', '')
            chat_id = telegram_settings.get('chat_id', '')
            
            if bot_token and chat_id:
                import requests
                
                # Fetch recent messages from Telegram
                response = requests.get(
                    f'https://api.telegram.org/bot{bot_token}/getUpdates',
                    params={'limit': 100}  # Get last 100 updates
                )
                
                if response.status_code == 200:
                    updates = response.json().get('result', [])
                    
                    # Process messages and add them to our local storage
                    for update in updates:
                        if 'message' in update:
                            message = update['message']
                            
                            # Only process messages from our configured chat
                            if str(message.get('chat', {}).get('id', '')) == chat_id:
                                message_id = message.get('message_id', 0)
                                
                                # Check if we already have this message
                                existing_message = next(
                                    (msg for msg in telegram_messages 
                                     if msg.get('telegram_message_id') == message_id),
                                    None
                                )
                                
                                if not existing_message:
                                    # Determine if this is from bot or user
                                    from_user = message.get('from', {})
                                    is_bot = from_user.get('is_bot', False)
                                    
                                    formatted_message = {
                                        'content': message.get('text', ''),
                                        'timestamp': message.get('date', 0),
                                        'type': 'outgoing' if is_bot else 'incoming',
                                        'from_username': from_user.get('username', ''),
                                        'from_first_name': from_user.get('first_name', ''),
                                        'telegram_message_id': message_id,
                                        'status': 'delivered'
                                    }
                                    
                                    # Convert timestamp to ISO format
                                    if isinstance(formatted_message['timestamp'], int):
                                        from datetime import datetime
                                        formatted_message['timestamp'] = datetime.fromtimestamp(
                                            formatted_message['timestamp']
                                        ).isoformat()
                                    
                                    telegram_messages.append(formatted_message)
        
        # Sort messages by timestamp and return
        sorted_messages = sorted(telegram_messages, key=lambda x: x.get('timestamp', ''))
        return jsonify(sorted_messages)
        
    except Exception as e:
        print(f"Error fetching telegram messages: {e}")
        return jsonify(telegram_messages[-50:])  # Return last 50 messages as fallback

@app.route('/api/fetch_telegram_history', methods=['POST'])
def fetch_telegram_history():
    """Fetch message history from Telegram API"""
    try:
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        
        if not telegram_settings.get('enabled'):
            return jsonify({'success': False, 'error': 'Telegram not enabled'})
        
        bot_token = telegram_settings.get('bot_token', '')
        chat_id = telegram_settings.get('chat_id', '')
        
        if not bot_token or not chat_id:
            return jsonify({'success': False, 'error': 'Bot token or chat ID not configured'})
        
        import requests
        
        # Fetch message history from Telegram
        response = requests.get(
            f'https://api.telegram.org/bot{bot_token}/getUpdates',
            params={'limit': 100}  # Get last 100 updates
        )
        
        if response.status_code != 200:
            return jsonify({'success': False, 'error': 'Failed to fetch messages from Telegram'})
        
        updates = response.json().get('result', [])
        new_messages_count = 0
        
        # Process messages and add them to our local storage
        for update in updates:
            if 'message' in update:
                message = update['message']
                
                # Only process messages from our configured chat
                if str(message.get('chat', {}).get('id', '')) == chat_id:
                    message_id = message.get('message_id', 0)
                    
                    # Check if we already have this message
                    existing_message = next(
                        (msg for msg in telegram_messages 
                         if msg.get('telegram_message_id') == message_id),
                        None
                    )
                    
                    if not existing_message:
                        # Determine if this is from bot or user
                        from_user = message.get('from', {})
                        is_bot = from_user.get('is_bot', False)
                        
                        # Convert timestamp
                        timestamp = datetime.fromtimestamp(message.get('date', 0))
                        
                        telegram_entry = {
                            'timestamp': timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                            'type': 'outgoing' if is_bot else 'incoming',
                            'content': message.get('text', '[Non-text message]'),
                            'status': 'delivered',
                            'telegram_message_id': message_id,
                            'from_username': from_user.get('username', ''),
                            'from_first_name': from_user.get('first_name', ''),
                            'from_last_name': from_user.get('last_name', ''),
                            'is_bot': is_bot
                        }
                        
                        telegram_messages.append(telegram_entry)
                        new_messages_count += 1
        
        # Sort messages by timestamp
        telegram_messages.sort(key=lambda x: x['timestamp'])
        
        # Keep only last 500 messages
        if len(telegram_messages) > 500:
            telegram_messages[:] = telegram_messages[-500:]
        
        web_logger.info(f"Fetched {new_messages_count} new messages from Telegram history")
        
        return jsonify({
            'success': True,
            'new_messages': new_messages_count,
            'total_messages': len(telegram_messages)
        })
        
    except Exception as e:
        web_logger.error(f"Error fetching Telegram history: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/applications')
def get_applications():
    """Get applied listings"""
    db = load_applications_db()
    applications = db.get('applied_listings', {})
    
    # Format applications for frontend
    formatted_apps = []
    for obid, app_data in applications.items():
        listing_details = app_data.get('listing_details', {})
        
        # Skip entries without proper listing details (legacy entries)
        if not listing_details or listing_details.get('title', 'N/A') == 'N/A':
            print(f"Skipping application {obid} - no listing details")
            continue
            
        formatted_apps.append({
            'obid': obid,
            'date': app_data.get('applied_date', ''),
            'mode': 'Test' if app_data.get('test_mode', True) else 'Live',
            'fields_count': len(app_data.get('application_data', {}).get('fields', [])),
            'has_archived': has_archived_listing(obid),
            'listing_details': {
                'title': listing_details.get('title', 'N/A'),
                'price': listing_details.get('price', 'N/A'),
                'rooms': listing_details.get('rooms', 'N/A'),
                'sqm': listing_details.get('sqm', 'N/A'),
                'contact_name': listing_details.get('contact_name', 'N/A'),
                'address': listing_details.get('address', 'N/A'),
                'saved_search': listing_details.get('saved_search', 'N/A')
            }
        })
    
    # Sort by applied date (newest first)
    formatted_apps.sort(key=lambda x: x['date'], reverse=True)
    
    print(f"Returning {len(formatted_apps)} applications with valid listing details")
    return jsonify({'applications': formatted_apps})

@app.route('/api/configuration')
def get_configuration():
    """Get current configuration"""
    db = load_applications_db()
    return jsonify(db)

@app.route('/api/configuration', methods=['POST'])
def save_configuration():
    """Save configuration"""
    try:
        new_config = request.json
        if save_applications_db(new_config):
            web_logger.info("Configuration updated via web interface")
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Failed to save configuration'})
    except Exception as e:
        web_logger.error(f"Error saving configuration: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/start_monitoring', methods=['POST'])
def start_monitoring():
    """Start monitoring"""
    global is_monitoring, monitoring_thread
    
    if not is_monitoring:
        is_monitoring = True
        monitoring_thread = threading.Thread(target=monitoring_worker, daemon=True)
        monitoring_thread.start()
        web_logger.info("Monitoring started via web interface")
        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'error': 'Monitoring already running'})

@app.route('/api/stop_monitoring', methods=['POST'])
def stop_monitoring():
    """Stop monitoring"""
    global is_monitoring
    
    if is_monitoring:
        is_monitoring = False
        web_logger.info("Monitoring stopped via web interface")
        return jsonify({'success': True})
    else:
        return jsonify({'success': False, 'error': 'Monitoring not running'})

@app.route('/api/test_telegram', methods=['POST'])
def test_telegram():
    """Test Telegram connection"""
    try:
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        
        if not telegram_settings.get('enabled'):
            return jsonify({'success': False, 'error': 'Telegram not enabled'})
        
        # Create temporary manipulator to test Telegram
        temp_manipulator = ImmoScoutWebManipulator(remote_debugging_port=9222)
        temp_manipulator.applications_db = db
        
        success = temp_manipulator.send_telegram_message(
            "🧪 Test message from ImmoMate Web Interface\n\nTelegram connection is working properly! ✅"
        )
        
        if success:
            WebTelegramLogger.log_telegram_message('test', 'Test message sent from web interface', 'sent')
            web_logger.info("Telegram test message sent successfully")
            return jsonify({'success': True})
        else:
            web_logger.error("Failed to send Telegram test message")
            return jsonify({'success': False, 'error': 'Failed to send test message'})
            
    except Exception as e:
        web_logger.error(f"Error testing Telegram: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/setup_telegram', methods=['POST'])
def setup_telegram():
    """Auto-configure Telegram bot"""
    try:
        data = request.json
        bot_token = data.get('bot_token', '').strip()
        
        if not bot_token:
            return jsonify({'success': False, 'error': 'Bot token is required'})
        
        # Import requests for API calls
        import requests
        
        web_logger.info("Starting Telegram bot setup process...")
        
        # First, validate the bot token
        web_logger.info("Validating bot token...")
        response = requests.get(f'https://api.telegram.org/bot{bot_token}/getMe')
        if response.status_code != 200:
            web_logger.error("Bot token validation failed")
            return jsonify({'success': False, 'error': 'Invalid bot token - please check your token'})
        
        bot_info = response.json()
        if not bot_info.get('ok'):
            web_logger.error("Bot token validation failed - API returned not ok")
            return jsonify({'success': False, 'error': 'Invalid bot token - API returned error'})
        
        bot_username = bot_info.get('result', {}).get('username', 'Unknown')
        web_logger.info(f"✅ Bot token validated successfully. Bot: @{bot_username}")
        
        # Get current update offset to ignore old messages
        web_logger.info("Getting current message offset...")
        response = requests.get(f'https://api.telegram.org/bot{bot_token}/getUpdates')
        if response.status_code == 200:
            updates = response.json().get('result', [])
            # Get the latest update_id to use as offset
            offset = max([update.get('update_id', 0) for update in updates], default=0) + 1
            web_logger.info(f"Set message offset to {offset}")
        else:
            offset = 0
            web_logger.warning("Could not get message offset, starting from 0")
        
        web_logger.info("🎯 Ready to receive messages! Waiting for user to send a message...")
        
        # Wait for new message (up to 30 seconds)
        chat_id = None
        start_time = time.time()
        timeout = 30  # 30 seconds timeout
        last_log_time = 0
        
        while time.time() - start_time < timeout and not chat_id:
            try:
                # Log progress every 5 seconds
                current_time = time.time()
                if current_time - last_log_time > 5:
                    remaining_time = int(timeout - (current_time - start_time))
                    web_logger.info(f"⏳ Still waiting for message... {remaining_time}s remaining")
                    last_log_time = current_time
                
                # Get new updates with offset to only get new messages
                response = requests.get(
                    f'https://api.telegram.org/bot{bot_token}/getUpdates',
                    params={'offset': offset, 'timeout': 2}
                )
                
                if response.status_code == 200:
                    updates = response.json().get('result', [])
                    
                    for update in updates:
                        if 'message' in update and 'chat' in update['message']:
                            chat_id = str(update['message']['chat']['id'])
                            user_info = update['message']['from']
                            user_name = user_info.get('first_name', 'Unknown')
                            if user_info.get('last_name'):
                                user_name += f" {user_info.get('last_name')}"
                            
                            message_text = update['message'].get('text', '[no text]')
                            web_logger.info(f"🎉 Message received from {user_name} (ID: {chat_id}): '{message_text}'")
                            
                            # Log this incoming message to our telegram log
                            WebTelegramLogger.log_telegram_message(
                                'incoming',
                                message_text,
                                'delivered',
                                {
                                    'telegram_message_id': update['message'].get('message_id', 0),
                                    'from_username': user_info.get('username', ''),
                                    'from_first_name': user_info.get('first_name', ''),
                                    'from_last_name': user_info.get('last_name', ''),
                                    'is_bot': user_info.get('is_bot', False)
                                }
                            )
                            break
                    
                    if updates:
                        # Update offset to mark these messages as processed
                        offset = max([update.get('update_id', 0) for update in updates]) + 1
                
                if not chat_id:
                    time.sleep(1)  # Wait 1 second before checking again
                    
            except Exception as e:
                web_logger.error(f"Error checking for messages: {e}")
                time.sleep(1)
        
        if not chat_id:
            web_logger.error("Timeout: No message received within 30 seconds")
            return jsonify({
                'success': False, 
                'error': 'No message received within 30 seconds. Please send a message to your bot and try again.'
            })
        
        web_logger.info(f"💾 Saving configuration with chat ID: {chat_id}")
        
        # Update the configuration
        db = load_applications_db()
        if 'settings' not in db:
            db['settings'] = {}
        
        db['settings']['telegram'] = {
            'enabled': True,
            'bot_token': bot_token,
            'chat_id': chat_id,
            'notify_missing_fields': True,
            'notify_new_applications': True,
            'notify_errors': True
        }
        
        if save_applications_db(db):
            web_logger.info("📤 Sending confirmation message to user...")
            
            # Send confirmation message
            try:
                confirmation_message = (
                    f"🎉 ImmoMate Bot Setup Complete!\n\n"
                    f"✅ Connected to bot: @{bot_username}\n"
                    f"✅ Chat ID configured: {chat_id}\n\n"
                    f"You will now receive notifications for:\n"
                    f"• 🔧 Missing form fields\n"
                    f"• 📝 New applications (success/failure)\n"
                    f"• 🚨 System errors\n\n"
                    f"Setup completed at {datetime.now().strftime('%H:%M:%S')} ✅"
                )
                
                response = requests.post(
                    f'https://api.telegram.org/bot{bot_token}/sendMessage',
                    json={
                        'chat_id': chat_id,
                        'text': confirmation_message,
                        'parse_mode': 'HTML'
                    }
                )
                
                if response.status_code == 200:
                    WebTelegramLogger.log_telegram_message(
                        'outgoing', 
                        confirmation_message, 
                        'sent',
                        {
                            'telegram_message_id': response.json().get('result', {}).get('message_id', 0),
                            'is_bot': True
                        }
                    )
                    web_logger.info("✅ Telegram bot setup completed successfully!")
                else:
                    WebTelegramLogger.log_telegram_message(
                        'outgoing', 
                        confirmation_message, 
                        'failed'
                    )
                    web_logger.warning("Configuration saved but confirmation message failed to send")
                
            except Exception as e:
                web_logger.warning(f"Configuration saved but confirmation message failed: {e}")
            
            return jsonify({
                'success': True, 
                'chat_id': chat_id,
                'bot_username': bot_username
            })
        else:
            web_logger.error("Failed to save configuration to database")
            return jsonify({'success': False, 'error': 'Failed to save configuration'})
            
    except Exception as e:
        web_logger.error(f"Error during Telegram setup: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/listing/<obid>')
def view_listing(obid):
    """View archived listing"""
    try:
        archived_file = find_archived_listing(obid)
        if archived_file:
            # Extract just the filename from the full path
            filename = os.path.basename(archived_file)
            return send_from_directory('downloaded_listings', filename)
        else:
            return "Listing archive not found", 404
    except Exception as e:
        web_logger.error(f"Error serving listing {obid}: {e}")
        return "Error serving listing", 500

@app.route('/api/archived_listings')
def get_archived_listings():
    """Get all available archived listings"""
    try:
        pattern = 'downloaded_listings/listing_*.html'
        files = glob.glob(pattern)
        
        archived_listings = []
        for file_path in files:
            filename = os.path.basename(file_path)
            # Extract obid and timestamp from filename
            # Format: listing_{obid}_{timestamp}.html
            parts = filename.replace('.html', '').split('_')
            if len(parts) >= 3:
                obid = parts[1]
                timestamp = '_'.join(parts[2:])  # In case timestamp has underscores
                archived_listings.append({
                    'obid': obid,
                    'timestamp': timestamp,
                    'filename': filename,
                    'url': f'/listing/{obid}'
                })
        
        # Sort by timestamp (newest first)
        archived_listings.sort(key=lambda x: x['timestamp'], reverse=True)
        return jsonify(archived_listings)
        
    except Exception as e:
        web_logger.error(f"Error getting archived listings: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/clear_test_data', methods=['POST'])
def clear_test_data():
    """Clear all applied listings and saved data for testing"""
    try:
        db = load_applications_db()
        
        # Check if test mode is enabled
        test_mode = db.get('settings', {}).get('test_mode', True)
        if not test_mode:
            return jsonify({'success': False, 'error': 'Clear function is only available in test mode'})
        
        # Count items before clearing
        applied_count = len(db.get('applied_listings', {}))
        saved_count = len(db.get('saved_listings', {}))
        
        # Clear applied listings
        db['applied_listings'] = {}
        
        # Clear saved listings (this allows re-processing the same listings)
        db['saved_listings'] = {}
        
        # Reset statistics
        if 'statistics' in db:
            db['statistics'] = {
                'total_applications': 0,
                'total_scans': db['statistics'].get('total_scans', 0),  # Keep scan count
                'last_scan': db['statistics'].get('last_scan'),
                'last_application': None,
                'scan_duration': db['statistics'].get('scan_duration', 0),
                'uptime_start': db['statistics'].get('uptime_start', datetime.now().isoformat())
            }
        
        # Save the cleared database
        if save_applications_db(db):
            # Update global statistics
            global statistics
            statistics['total_applications'] = 0
            statistics['last_application'] = None
            
            web_logger.info(f"Test data cleared: {applied_count} applied listings and {saved_count} saved listings removed")
            
            # Emit data refresh signal
            socketio.emit('data_refresh', {
                'timestamp': datetime.now().isoformat(),
                'data_cleared': True,
                'cleared_applied': applied_count,
                'cleared_saved': saved_count
            })
            
            return jsonify({
                'success': True,
                'cleared_applied': applied_count,
                'cleared_saved': saved_count,
                'message': f'Cleared {applied_count} applied listings and {saved_count} saved listings'
            })
        else:
            return jsonify({'success': False, 'error': 'Failed to save cleared database'})
            
    except Exception as e:
        web_logger.error(f"Error clearing test data: {e}")
        return jsonify({'success': False, 'error': str(e)})

@socketio.on('connect')
def handle_connect():
    """Handle WebSocket connection"""
    web_logger.info("Web interface client connected")
    emit('connected', {'status': 'connected'})

@socketio.on('disconnect')
def handle_disconnect():
    """Handle WebSocket disconnection"""
    web_logger.info("Web interface client disconnected")

def run_web_interface(host='localhost', port=5000, debug=False):
    """Run the web interface"""
    web_logger.info(f"Starting ImmoMate Web Interface on http://{host}:{port}")
    socketio.run(app, host=host, port=port, debug=debug, allow_unsafe_werkzeug=True)

if __name__ == '__main__':
    # Check if templates directory exists
    if not os.path.exists('templates'):
        print("Creating templates directory...")
        os.makedirs('templates')
    
    if not os.path.exists('static'):
        print("Creating static directory...")
        os.makedirs('static')
    
    print("ImmoMate Web Interface")
    print("=" * 40)
    print("Starting web server...")
    print("Access the interface at: http://localhost:5000")
    print("Press Ctrl+C to stop")
    
    run_web_interface(debug=True)
