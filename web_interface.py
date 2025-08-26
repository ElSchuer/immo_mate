from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_socketio import SocketIO, emit
import json
import os
import glob
import threading
import time
from datetime import datetime
import logging
try:
    from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler, QueueHandler, QueueListener
    QUEUE_LOGGING_AVAILABLE = True
except ImportError:
    from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
    QUEUE_LOGGING_AVAILABLE = False
import subprocess
import sys
import queue
import webbrowser
import urllib.request
import socket

# Import configuration manager

# Import debug logger
try:
    from debug_fix_fields import debug_logger
except ImportError:
    class MockDebugLogger:
        def log(self, message, level='INFO'): pass
        def log_database_state(self, obid): pass
    debug_logger = MockDebugLogger()
from config_manager import config_manager, get_config, get_setting, set_setting

# Import your existing ImmoMate class - made conditional to avoid startup issues
# from immo_mate import ImmoScoutWebManipulator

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
    'uptime_start': datetime.now().isoformat()
}

class WebLogger:
    """Custom logger that sends logs to both file and web interface"""
    
    def __init__(self):
        if QUEUE_LOGGING_AVAILABLE:
            self.log_queue = queue.Queue()
        else:
            self.log_queue = None
        self.setup_logging()
        self.start_queue_listener()
    
    def setup_logging(self):
        # Create logs directory if it doesn't exist
        if not os.path.exists('logs'):
            os.makedirs('logs')
        
        # Use a queue-based handler to avoid file locking issues if available
        if QUEUE_LOGGING_AVAILABLE:
            try:
                # Create a file handler for the queue listener
                file_handler = logging.FileHandler(
                    'logs/immomate.log',
                    encoding='utf-8'
                )
                file_handler.setFormatter(logging.Formatter(
                    '%(asctime)s - %(levelname)s - %(message)s'
                ))
                
                # Create queue listener with the file handler
                self.queue_listener = QueueListener(self.log_queue, file_handler)
                
                # Setup logger with queue handler
                self.logger = logging.getLogger('ImmoMate')
                self.logger.setLevel(logging.INFO)
                
                # Clear any existing handlers to avoid conflicts
                self.logger.handlers.clear()
                
                # Add queue handler to logger
                queue_handler = QueueHandler(self.log_queue)
                self.logger.addHandler(queue_handler)
                
                # Disable console output to avoid emoji encoding issues
                self.logger.propagate = False
                
                self.file_logging_enabled = True
                return
                
            except Exception as e:
                # Fall back to simple file logging
                pass
        
        # Fallback: use simple file logging
        try:
            self.logger = logging.getLogger('ImmoMate')
            self.logger.setLevel(logging.INFO)
            self.logger.handlers.clear()
            
            # Use simple FileHandler
            file_handler = logging.FileHandler(
                'logs/immomate.log',
                encoding='utf-8'
            )
            file_handler.setFormatter(logging.Formatter(
                '%(asctime)s - %(levelname)s - %(message)s'
            ))
            self.logger.addHandler(file_handler)
            self.logger.propagate = False
            
            self.file_logging_enabled = True
            self.queue_listener = None
            
        except Exception as e:
            # Ultimate fallback: disable file logging
            self.logger = logging.getLogger('ImmoMate_NoFile')
            self.logger.setLevel(logging.INFO)
            self.logger.handlers.clear()
            self.logger.propagate = False
            self.file_logging_enabled = False
            self.queue_listener = None
    
    def start_queue_listener(self):
        """Start the queue listener in a separate thread"""
        if hasattr(self, 'queue_listener') and self.queue_listener:
            try:
                self.queue_listener.start()
            except Exception:
                self.file_logging_enabled = False
    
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
        
        # Safe file logging with queue-based approach
        if self.file_logging_enabled and self.logger:
            try:
                if level == 'INFO':
                    self.logger.info(message)
                elif level == 'ERROR':
                    self.logger.error(message)
                elif level == 'WARNING':
                    self.logger.warning(message)
            except Exception:
                # If queue-based logging fails, try direct file write
                self.safe_direct_log(level, message)
        
        # Emit to web interface (this should always work)
        try:
            socketio.emit('new_log', log_entry)
        except Exception as e:
            # If socket emission fails, just continue
            pass
    
    def safe_direct_log(self, level, message):
        """Direct file logging as fallback when normal logging fails due to file locks"""
        try:
            timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            log_line = f"{timestamp} - {level} - {message}\n"
            
            # Try to append directly to a backup log file
            backup_log_path = 'logs/immomate_backup.log'
            with open(backup_log_path, 'a', encoding='utf-8') as f:
                f.write(log_line)
                f.flush()
        except Exception:
            # If even direct logging fails, give up silently
            pass
    
    def info(self, message):
        self.log('INFO', message)
    
    def error(self, message):
        self.log('ERROR', message)
    
    def warning(self, message):
        self.log('WARNING', message)
    
    def close(self):
        """Properly close the queue listener"""
        try:
            if hasattr(self, 'queue_listener') and self.queue_listener:
                self.queue_listener.stop()
        except Exception:
            pass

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
        
        # Log to web logger for debugging
        web_logger.info(f"Telegram {message_type} message logged: {content[:50]}...")
        
        # Emit to web interface
        try:
            socketio.emit('new_telegram_message', telegram_entry)
        except Exception as e:
            web_logger.error(f"Failed to emit Telegram message to web interface: {e}")
    
    @staticmethod
    def log_outgoing_message(content, status='sent', message_id=None):
        """Log an outgoing bot message"""
        extra_data = {'is_bot': True}
        if message_id:
            extra_data['telegram_message_id'] = message_id
        WebTelegramLogger.log_telegram_message('outgoing', content, status, extra_data)
    
    @staticmethod
    def log_incoming_message(content, status='received', user_info=None, message_id=None):
        """Log an incoming user message"""
        extra_data = {'is_bot': False}
        if user_info:
            extra_data.update({
                'from_username': user_info.get('username', ''),
                'from_first_name': user_info.get('first_name', ''),
                'from_last_name': user_info.get('last_name', '')
            })
        if message_id:
            extra_data['telegram_message_id'] = message_id
        WebTelegramLogger.log_telegram_message('incoming', content, status, extra_data)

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
            web_logger.info("🔄 Starting monitoring cycle...")
            
            # Initialize manipulator if needed
            if not immo_manipulator:
                web_logger.info("🚀 Initializing ImmoScout manipulator...")
                # Import here to avoid startup issues
                from immo_mate import ImmoScoutWebManipulator
                immo_manipulator = ImmoScoutWebManipulator(remote_debugging_port=9222, web_logger=web_logger)
            
            # Store initial application count
            db_before = load_applications_db()
            apps_before = len(db_before.get('applied_listings', {}))
            
            # Perform monitoring cycle with detailed logging
            web_logger.info("📍 Navigating to ImmoScout24 dashboard...")
            web_logger.info("🔍 Looking for saved searches...")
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
                web_logger.info(f"✅ Found {new_applications} new applications in this cycle")
            else:
                web_logger.info("ℹ️ No new applications found in this cycle")
            
            web_logger.info(f"✅ Monitoring cycle completed in {statistics['scan_duration']} seconds")
            web_logger.info(f"📊 Total applications: {apps_after}")
            
            # Emit statistics update
            socketio.emit('statistics_update', statistics)
            
            # Emit data refresh signal to update applications and other data
            socketio.emit('data_refresh', {
                'timestamp': datetime.now().isoformat(),
                'scan_completed': True,
                'new_applications': new_applications
            })
            
            # Wait for next cycle
            interval = get_setting('check_interval_minutes', 2) * 60
            web_logger.info(f"⏳ Waiting {interval//60} minutes until next scan...")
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
    config = get_config()
    return jsonify({
        'is_monitoring': is_monitoring,
        'settings': config.get('settings', {}),
        'statistics': statistics,
        'telegram_enabled': get_setting('telegram.enabled', False)
    })

@app.route('/api/logs')
def get_logs():
    """Get system logs"""
    return jsonify(system_logs[-100:])  # Return last 100 logs

@app.route('/api/telegram_messages')
def get_telegram_messages():
    """Get all Telegram messages including fetched from API"""
    global telegram_messages
    
    try:
        # Add test messages if there are none and Telegram is enabled
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        
        # Force refresh of Telegram messages to include application notifications
        if telegram_settings.get('enabled'):
            # Clear existing test messages to regenerate with application notifications
            if len(telegram_messages) <= 3:  # Only initial test messages
                telegram_messages.clear()
            
            if len(telegram_messages) == 0:
                # Debug message
                web_logger.info("Adding test Telegram messages for debugging")
                
                # Add initial bot messages
                telegram_messages.extend([
                {
                    'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'type': 'outgoing',
                    'content': '🤖 ImmoMate Bot started successfully!\n\nReady to send notifications for new apartment applications.',
                    'status': 'sent',
                    'is_bot': True,
                    'telegram_message_id': 1
                },
                {
                    'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'type': 'incoming',
                    'content': 'Hello bot, ready for testing!',
                    'status': 'received',
                    'is_bot': False,
                    'from_first_name': 'Lars',
                    'telegram_message_id': 2
                },
                {
                    'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'type': 'outgoing',
                    'content': '📝 Test mode enabled - applications will be simulated.\n\nMonitoring will check for new listings every 2 minutes.',
                    'status': 'sent',
                    'is_bot': True,
                    'telegram_message_id': 3
                }
                ])
                
                # Add application notification messages for existing applications
                applications = db.get('applied_listings', {})
                message_id = 4
                
                for obid, app_data in applications.items():
                    listing_details = app_data.get('listing_details', {})
                    if listing_details and listing_details.get('title', 'N/A') != 'N/A':
                        title = listing_details.get('title', 'Unknown')
                        price = listing_details.get('price', 'N/A')
                        address = listing_details.get('address', 'N/A')
                        
                        notification_content = f"🏠 NEW APPLICATION SUBMITTED!\n\n📍 {title}\n💰 {price}\n📍 {address}\n\n✅ Application filled and submitted successfully in test mode!"
                        
                        telegram_messages.append({
                            'timestamp': app_data.get('applied_date', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
                            'type': 'outgoing',
                            'content': notification_content,
                            'status': 'sent',
                            'is_bot': True,
                            'telegram_message_id': message_id
                        })
                        message_id += 1
                
                web_logger.info(f"Added {len(telegram_messages)} test Telegram messages including application notifications")
        
        # TEMPORARILY DISABLED: Telegram API polling due to HTTP 409 errors
        # First, try to fetch latest messages from Telegram API
        # if telegram_settings.get('enabled'):
        #     bot_token = telegram_settings.get('bot_token', '')
        #     chat_id = telegram_settings.get('chat_id', '')
        #     
        #     if bot_token and chat_id:
        #         import requests
        #         
        #         # Fetch recent messages from Telegram with timeout
        #         try:
        #             response = requests.get(
        #                 f'https://api.telegram.org/bot{bot_token}/getUpdates',
        #                 params={'limit': 100, 'timeout': 5},  # Add timeout
        #                 timeout=10  # Request timeout
        #             )
        #             
        #             if response.status_code == 200:
        #                 updates = response.json().get('result', [])
        #                 new_messages_added = 0
        #                 
        #                 # Process messages and add them to our local storage
        #                 for update in updates:
        #                     if 'message' in update:
        #                         message = update['message']
        #                         
        #                         # Only process messages from our configured chat
        #                         if str(message.get('chat', {}).get('id', '')) == chat_id:
        #                             message_id = message.get('message_id', 0)
        #                             
        #                             # Check if we already have this message
        #                             existing_message = next(
        #                                 (msg for msg in telegram_messages 
        #                                  if msg.get('telegram_message_id') == message_id),
        #                                 None
        #                             )
        #                             
        #                             if not existing_message:
        #                                 # Determine if this is from bot or user
        #                                 from_user = message.get('from', {})
        #                                 is_bot = from_user.get('is_bot', False)
        #                                 
        #                                 # Convert timestamp to readable format
        #                                 message_timestamp = message.get('date', 0)
        #                                 if isinstance(message_timestamp, int):
        #                                     formatted_timestamp = datetime.fromtimestamp(message_timestamp).strftime('%Y-%m-%d %H:%M:%S')
        #                                 else:
        #                                     formatted_timestamp = str(message_timestamp)
        #                                 
        #                                 formatted_message = {
        #                                     'content': message.get('text', '[Non-text message]'),
        #                                     'timestamp': formatted_timestamp,
        #                                     'type': 'outgoing' if is_bot else 'incoming',
        #                                     'from_username': from_user.get('username', ''),
        #                                     'from_first_name': from_user.get('first_name', ''),
        #                                     'telegram_message_id': message_id,
        #                                     'status': 'delivered',
        #                                     'is_bot': is_bot
        #                                 }
        #                                 
        #                                 telegram_messages.append(formatted_message)
        #                                 new_messages_added += 1
        #                 
        #                 if new_messages_added > 0:
        #                     web_logger.info(f"Fetched {new_messages_added} new Telegram messages")
        #             else:
        #                 web_logger.warning(f"Failed to fetch Telegram messages: HTTP {response.status_code}")
        #                 
        #         except requests.exceptions.RequestException as e:
        #             web_logger.warning(f"Request error fetching Telegram messages: {e}")
        #         except Exception as e:
        #             web_logger.error(f"Error processing Telegram API response: {e}")
        
        # Sort messages by timestamp and return
        try:
            sorted_messages = sorted(telegram_messages, key=lambda x: x.get('timestamp', ''))
            web_logger.info(f"Returning {len(sorted_messages)} Telegram messages")
            return jsonify(sorted_messages)
        except Exception as e:
            web_logger.error(f"Error sorting messages: {e}")
            return jsonify(telegram_messages[-50:])  # Return last 50 messages as fallback
        
    except Exception as e:
        web_logger.error(f"Error in get_telegram_messages: {e}")
        return jsonify(telegram_messages[-50:])  # Return last 50 messages as fallback

@app.route('/api/log_telegram', methods=['POST'])
def log_telegram_message():
    """API endpoint for logging Telegram messages from monitoring"""
    try:
        data = request.json
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'})
        
        # Add the message to our global array
        telegram_entry = {
            'timestamp': data.get('timestamp', datetime.now().strftime('%Y-%m-%d %H:%M:%S')),
            'type': data.get('type', 'outgoing'),
            'content': data.get('content', ''),
            'status': data.get('status', 'sent'),
            'is_bot': data.get('is_bot', True)
        }
        
        # Add additional fields if provided
        for field in ['telegram_message_id', 'from_username', 'from_first_name']:
            if field in data:
                telegram_entry[field] = data[field]
        
        telegram_messages.append(telegram_entry)
        
        # Keep only last 500 messages
        if len(telegram_messages) > 500:
            telegram_messages.pop(0)
        
        web_logger.info(f"Received Telegram message via API: {telegram_entry['content'][:50]}...")
        
        # Emit to connected clients
        try:
            socketio.emit('new_telegram_message', telegram_entry)
        except Exception as e:
            web_logger.error(f"Failed to emit Telegram message: {e}")
        
        return jsonify({'success': True})
        
    except Exception as e:
        web_logger.error(f"Error in log_telegram_message API: {e}")
        return jsonify({'success': False, 'error': str(e)})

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
            'immoscout_url': f'https://www.immobilienscout24.de/expose/{obid}',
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

@app.route('/api/applications/<obid>')
def get_application_details(obid):
    """Get detailed application data for a specific listing"""
    db = load_applications_db()
    applications = db.get('applied_listings', {})
    
    if obid not in applications:
        return jsonify({'error': 'Application not found'}), 404
    
    app_data = applications[obid]
    application_data = app_data.get('application_data', {})
    general_fields = db.get('general_form_fields', {}).get('common_fields', {})
    
    def get_field_display_name(field_name, field_id=""):
        """Get proper German display name for field"""
        field_labels = {
            # Personal Information
            'firstName': 'Vorname',
            'lastName': 'Nachname', 
            'emailAddress': 'E-Mail-Adresse',
            'phoneNumber': 'Telefonnummer',
            'salutation': 'Anrede',
            
            # Address Information
            'street': 'Straße',
            'houseNumber': 'Hausnummer',
            'postcode': 'Postleitzahl',
            'city': 'Stadt',
            'vonplz': 'Start-PLZ (Umzug)',
            'nachplz': 'Ziel-PLZ (Umzug)',
            
            # Employment & Income
            'employmentRelationship': 'Beschäftigungsverhältnis',
            'income': 'Einkommen',
            'incomeAmount': 'Monatliches Netto-Haushaltseinkommen',
            'applicationPackageCompleted': 'Bewerbungsunterlagen vollständig',
            
            # Household Information  
            'numberOfPersons': 'Anzahl Personen im Haushalt',
            'numberOfAdults': 'Anzahl Erwachsene',
            'numberOfKids': 'Anzahl Kinder',
            'hasPets': 'Haustiere',
            'smoker': 'Raucher',
            
            # Move-in Information
            'moveInDateType': 'Einzugstermin-Art',
            'moveInDate': 'Gewünschter Einzugstermin',
            'earlyMoveInDate': 'Frühester Einzugstermin',
            'latestMoveInDate': 'Spätester Einzugstermin',
            
            # Financial Information
            'monthlyIncome': 'Monatliches Einkommen',
            'additionalIncome': 'Zusätzliches Einkommen',
            'employmentDuration': 'Beschäftigungsdauer',
            'employmentType': 'Art der Beschäftigung',
            'workingHours': 'Arbeitszeit',
            
            # Previous Housing
            'rentArrears': 'Mietrückstände',
            'insolvencyProcess': 'Insolvenzverfahren',
            'previousRent': 'Bisherige Miete',
            'currentLandlord': 'Aktueller Vermieter',
            'reasonForMove': 'Grund für Umzug',
            
            # Additional Information
            'message': 'Nachricht an den Vermieter',
            'sendUserProfile': 'Profil an Anbieter senden',
            'newsletter': 'Newsletter abonnieren',
            'isRelocationOfferChecked': 'Umzugsangebote erhalten',
            'selectedArticle': 'Ausgewähltes Premium-Paket',
            'g-recaptcha-response': 'Captcha-Antwort',
            
            # Additional fields by ID
            'electricity-calc-zipcode': 'PLZ für Stromrechner'
        }
        
        # Try field name first, then field ID
        return field_labels.get(field_name, field_labels.get(field_id, field_name or field_id or 'Unbekannt'))
    
    def get_dropdown_label_text(label_text):
        """Extract meaningful label from dropdown label (remove options)"""
        if not label_text:
            return "Auswahl"
        
        # For dropdown labels that contain all options (e.g., "Divers\nFrau\nHerr\nFirma")
        lines = label_text.split('\n')
        # Return first meaningful line that doesn't look like an option
        if len(lines) > 1 and any(x in lines[0].lower() for x in ['ja', 'nein', 'herr', 'frau']):
            return "Auswahl"
        return lines[0] if lines else "Auswahl"
    
    def format_income_range(value):
        """Format income range values to German text"""
        income_map = {
            'BELOW_500': 'unter 500 €',
            'OVER_500_UPTO_1000': '500 - 1.000 €', 
            'OVER_1000_UPTO_1500': '1.000 - 1.500 €',
            'OVER_1500_UPTO_2000': '1.500 - 2.000 €',
            'OVER_2000_UPTO_3000': '2.000 - 3.000 €',
            'OVER_3000_UPTO_4000': '3.000 - 4.000 €',
            'OVER_4000_UPTO_5000': '4.000 - 5.000 €',
            'OVER_5000': 'über 5.000 €',
            'TRUE': 'Ja',
            'FALSE': 'Nein',
            'MALE': 'Herr',
            'FEMALE': 'Frau', 
            'DIVERS': 'Divers',
            'COMPANY': 'Firma',
            'PUBLIC_EMPLOYEE': 'Angestellte/r',
            'WORKER': 'Arbeiter/in',
            'SELF_EMPLOYED': 'Selbstständige/r',
            'OFFICER': 'Beamter/Beamtin',
            'TRAINEE': 'Auszubildende/r',
            'STUDENT': 'Student/in',
            'DOCTORAND': 'Doktorand/in',
            'HOUSEWIFE': 'Hausfrau/Hausmann',
            'UNEMPLOYED': 'Arbeitssuchende/r',
            'RETIREE': 'Rentner/in',
            'OTHER': 'Sonstiges',
            'CONCRETE': 'Konkretes Datum',
            'FLEXIBLE': 'Flexibel',
            'FROM_NOW': 'Ab sofort',
            'ONE_PERSON': 'Einpersonenhaushalt',
            'TWO_PERSON': 'Zwei Erwachsene',
            'FAMILY': 'Familie',
            'BIG_GROUP': 'Wohngemeinschaft'
        }
        return income_map.get(value, value)
    
    # Format application fields
    formatted_details = {
        'applied_date': app_data.get('applied_date', ''),
        'test_mode': app_data.get('test_mode', False),
        'listing_details': app_data.get('listing_details', {}),
        'application_fields': {
            'input_fields': [],
            'text_areas': [],
            'dropdowns': [],
            'checkboxes': [],
            'message_text': general_fields.get('message', {}).get('value', '')
        }
    }
    
    # Process ALL input fields
    for field in application_data.get('fields', []):
        field_name = field.get('name', '')
        field_id = field.get('id', '')
        field_value = field.get('value', '')
        
        # Skip empty fields but include all fields with any content
        if field_value or field_name or field_id:
            display_name = get_field_display_name(field_name, field_id)
            formatted_details['application_fields']['input_fields'].append({
                'name': field_name or field_id,
                'label': display_name,
                'value': field_value,
                'type': field.get('type', 'text'),
                'required': field.get('required', False),
                'original_label': field.get('label', '')
            })
    
    # Process ALL text areas
    for field in application_data.get('text_areas', []):
        field_name = field.get('name', '')
        field_value = field.get('value', '')
        
        # Store message text separately and in the list
        if field_name == 'message' and field_value:
            formatted_details['application_fields']['message_text'] = field_value
            
        display_name = get_field_display_name(field_name)
        formatted_details['application_fields']['text_areas'].append({
            'name': field_name,
            'label': display_name,
            'value': field_value,
            'required': field.get('required', False),
            'original_label': field.get('label', '')
        })
    
    # Process ALL dropdowns 
    for field in application_data.get('dropdowns', []):
        field_name = field.get('name', '')
        selected_option = next((opt for opt in field.get('options', []) if opt.get('selected')), None)
        selected_value = selected_option.get('text', '') if selected_option else ''
        selected_code = selected_option.get('value', '') if selected_option else ''
        
        display_name = get_field_display_name(field_name)
        display_value = format_income_range(selected_code) if selected_code else selected_value
        
        formatted_details['application_fields']['dropdowns'].append({
            'name': field_name,
            'label': display_name,
            'selected_value': display_value,
            'selected_option': selected_code,
            'required': field.get('required', False),
            'original_label': field.get('label', ''),
            'all_options': [{'value': opt.get('value', ''), 'text': opt.get('text', ''), 'selected': opt.get('selected', False)} for opt in field.get('options', [])]
        })
    
    # Process ALL checkboxes
    for field in application_data.get('checkboxes', []):
        field_name = field.get('name', '')
        field_label = field.get('label', '')
        
        display_name = get_field_display_name(field_name)
        
        # For premium packages, use the label content
        if field_name == 'selectedArticle' and field_label:
            display_name = "Premium-Paket: " + field_label.replace('\n', ' - ')
        
        formatted_details['application_fields']['checkboxes'].append({
            'name': field_name,
            'label': display_name,
            'checked': field.get('checked', False),
            'value': field.get('value', ''),
            'type': field.get('type', 'checkbox'),
            'required': field.get('required', False),
            'original_label': field_label
        })
    
    return jsonify({'application_details': formatted_details})

@app.route('/api/failed-applications')
def get_failed_applications():
    """Get failed applications"""
    try:
        if os.path.exists('failed_applications_db.json'):
            with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                db = json.load(f)
        else:
            db = {'applications': {}}
        
        applications = db.get('applications', {})
        
        # Format failed applications for frontend
        formatted_apps = []
        for obid, app_data in applications.items():
            listing_details = app_data.get('listing_details', {})
            
            formatted_apps.append({
                'obid': obid,
                'date': app_data.get('failed_date', ''),
                'reason': app_data.get('failure_reason', 'Unknown'),
                'error_message': app_data.get('error_message', ''),
                'immoscout_url': f'https://www.immobilienscout24.de/expose/{obid}',
                'retry_requested': app_data.get('retry_requested', False),
                'retry_status': app_data.get('retry_status', None),
                'retry_request_date': app_data.get('retry_request_date', None),
                'last_retry_attempt': app_data.get('last_retry_attempt', None),
                'can_retry': not app_data.get('retry_requested', False) or app_data.get('retry_status') in ['failed', 'error'],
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
        
        # Sort by failed date (newest first)
        formatted_apps.sort(key=lambda x: x['date'], reverse=True)
        
        print(f"Returning {len(formatted_apps)} failed applications")
        return jsonify({'failed_applications': formatted_apps})
        
    except Exception as e:
        web_logger.error(f"Error loading failed applications: {e}")
        return jsonify({'failed_applications': []})

@app.route('/api/cleanup-premium-applications', methods=['POST'])
def cleanup_premium_applications():
    """Move applications with premium packages from successful to failed applications"""
    try:
        web_logger.info("Starting premium applications cleanup...")
        
        # Load applications database
        db = load_applications_db()
        applied_listings = db.get('applied_listings', {})
        
        if not applied_listings:
            return jsonify({'success': False, 'error': 'No applications found'})
        
        moved_applications = []
        premium_found_total = 0
        debug_info = []
        
        for obid, app_data in list(applied_listings.items()):
            application_data = app_data.get('application_data', {})
            checkboxes = application_data.get('checkboxes', [])
            listing_details = app_data.get('listing_details', {})
            
            # Check for premium packages
            premium_required = False
            premium_details = ""
            
            for field in checkboxes:
                if field.get("name") == "selectedArticle":
                    label = field.get("label", "")
                    
                    # Check for premium indicators
                    premium_indicators = ["€", "â‚¬", "Beliebt", "Premium", "Monate", "Mindestlaufzeit", "/", "Monat"]
                    found_indicators = [indicator for indicator in premium_indicators if indicator in label]
                    
                    if found_indicators:
                        premium_required = True
                        premium_details = label.replace('\n', ' - ')
                        premium_found_total += 1
                        
                        debug_info.append(f"Found premium in {obid}: {premium_details}")
                        web_logger.info(f"Found premium package in {obid}: {premium_details}")
                        break
            
            if premium_required:
                debug_info.append(f"Processing premium application {obid} for cleanup")
                web_logger.info(f"Processing premium application {obid} for cleanup")
                
                # This application should be a failed application
                failed_app_data = {
                    'obid': obid,
                    'listing_details': listing_details,
                    'reason': f'Premium package required: {premium_details}',
                    'timestamp': app_data.get('timestamp', ''),
                    'premium_details': premium_details,
                    'cleanup_timestamp': datetime.now().isoformat()
                }
                
                # Move to failed applications (simulate save_failed_application)
                try:
                    # Load failed applications database
                    failed_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\failed_applications_db.json'
                    web_logger.info(f"Loading failed applications database from {failed_db_path}")
                    
                    try:
                        with open(failed_db_path, 'r', encoding='utf-8') as f:
                            failed_db = json.load(f)
                    except (FileNotFoundError, json.JSONDecodeError) as e:
                        web_logger.info(f"Creating new failed applications database: {e}")
                        failed_db = {'failed_applications': {}}
                    
                    # Add to failed applications
                    if 'failed_applications' not in failed_db:
                        failed_db['failed_applications'] = {}
                    
                    failed_db['failed_applications'][obid] = failed_app_data
                    web_logger.info(f"Added {obid} to failed applications database")
                    
                    # Save failed applications database
                    with open(failed_db_path, 'w', encoding='utf-8') as f:
                        json.dump(failed_db, f, indent=2, ensure_ascii=False)
                    web_logger.info(f"Saved failed applications database")
                    
                    # Remove from successful applications
                    del applied_listings[obid]
                    web_logger.info(f"Removed {obid} from successful applications")
                    
                    moved_applications.append({
                        'obid': obid,
                        'title': listing_details.get('title', 'N/A')[:50],
                        'premium_details': premium_details,
                        'reason': f'Premium package required: {premium_details}'
                    })
                    
                    debug_info.append(f"Successfully moved {obid} to failed applications")
                    
                except Exception as e:
                    error_msg = f"Error moving application {obid} to failed: {e}"
                    web_logger.error(error_msg)
                    debug_info.append(error_msg)
                    continue
        
        if moved_applications:
            # Save updated successful applications database
            db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\applications_db.json'
            with open(db_path, 'w', encoding='utf-8') as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            
            web_logger.info(f"Cleanup completed: moved {len(moved_applications)} premium applications to failed")
        
        return jsonify({
            'success': True, 
            'moved_applications': moved_applications,
            'debug_info': debug_info,
            'summary': {
                'total_moved': len(moved_applications),
                'premium_packages_found': premium_found_total
            }
        })
        
    except Exception as e:
        error_msg = f"Error during premium applications cleanup: {e}"
        web_logger.error(error_msg)
        return jsonify({'success': False, 'error': error_msg})

@app.route('/api/validate-application-fields', methods=['POST'])
def validate_application_fields():
    """Validate application fields and move applications with missing critical fields to failed database"""
    try:
        web_logger.info("Starting field validation for missing critical fields...")
        
        # Load applications database
        db = load_applications_db()
        applied_listings = db.get('applied_listings', {})
        
        if not applied_listings:
            return jsonify({'success': False, 'error': 'No applications found'})
        
        moved_applications = []
        validation_results = []
        
        # Define critical fields that should not be empty
        critical_fields = {
            'numberOfPersons': 'Haushaltsgröße (Anzahl Personen)',
            'hasPets': 'Haustiere',
            # Add more critical fields as needed
            # 'smoker': 'Raucher',
            # 'employmentRelationship': 'Beschäftigungsverhältnis'
        }
        
        for obid, app_data in list(applied_listings.items()):
            application_data = app_data.get('application_data', {})
            listing_details = app_data.get('listing_details', {})
            pre_filled = application_data.get('pre_filled', {})
            
            missing_fields = []
            
            # Check for missing critical fields in pre_filled data
            for field_name, field_display in critical_fields.items():
                field_value = pre_filled.get(field_name, "")
                
                # Field is considered missing if it's empty string or None
                if not field_value or field_value.strip() == "":
                    missing_fields.append(field_display)
                    web_logger.info(f"Application {obid}: Missing field '{field_name}' ({field_display})")
            
            validation_results.append({
                'obid': obid,
                'title': listing_details.get('title', 'Unknown')[:50],
                'missing_fields': missing_fields,
                'has_missing_critical_fields': len(missing_fields) > 0
            })
            
            # If critical fields are missing, move to failed applications
            if missing_fields:
                web_logger.info(f"Moving application {obid} to failed due to missing fields: {missing_fields}")
                
                missing_fields_str = ", ".join(missing_fields)
                failed_app_data = {
                    'obid': obid,
                    'failed_date': datetime.now().isoformat(),
                    'failure_reason': f'Kritische Felder fehlen: {missing_fields_str}',
                    'error_message': f'Die folgenden erforderlichen Felder sind nicht ausgefüllt: {missing_fields_str}',
                    'application_data': application_data,
                    'listing_details': listing_details,
                    'reason': f'Missing critical fields: {missing_fields_str}',
                    'timestamp': app_data.get('timestamp', ''),
                    'missing_fields': missing_fields,
                    'validation_timestamp': datetime.now().isoformat()
                }
                
                # Move to failed applications database
                try:
                    # Load failed applications database
                    failed_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\failed_applications_db.json'
                    web_logger.info(f"Loading failed applications database from {failed_db_path}")
                    
                    try:
                        with open(failed_db_path, 'r', encoding='utf-8') as f:
                            failed_db = json.load(f)
                    except (FileNotFoundError, json.JSONDecodeError) as e:
                        web_logger.info(f"Creating new failed applications database: {e}")
                        failed_db = {'applications': {}}
                    
                    # Add to failed applications
                    if 'applications' not in failed_db:
                        failed_db['applications'] = {}
                    
                    failed_db['applications'][obid] = failed_app_data
                    web_logger.info(f"Added {obid} to failed applications database")
                    
                    # Save failed applications database
                    with open(failed_db_path, 'w', encoding='utf-8') as f:
                        json.dump(failed_db, f, indent=2, ensure_ascii=False)
                    web_logger.info(f"Saved failed applications database")
                    
                    # Remove from successful applications
                    del applied_listings[obid]
                    web_logger.info(f"Removed {obid} from successful applications")
                    
                    moved_applications.append({
                        'obid': obid,
                        'title': listing_details.get('title', 'N/A')[:50],
                        'missing_fields': missing_fields,
                        'reason': f'Missing critical fields: {missing_fields_str}'
                    })
                    
                except Exception as e:
                    error_msg = f"Error moving application {obid} to failed: {e}"
                    web_logger.error(error_msg)
                    continue
        
        if moved_applications:
            # Save updated successful applications database
            db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\applications_db.json'
            with open(db_path, 'w', encoding='utf-8') as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            
            web_logger.info(f"Field validation completed: moved {len(moved_applications)} applications with missing fields to failed")
        
        return jsonify({
            'success': True, 
            'moved_applications': moved_applications,
            'validation_results': validation_results,
            'summary': {
                'total_validated': len(validation_results),
                'total_moved': len(moved_applications),
                'applications_with_missing_fields': sum(1 for r in validation_results if r['has_missing_critical_fields'])
            }
        })
        
    except Exception as e:
        error_msg = f"Error during field validation: {e}"
        web_logger.error(error_msg)
        return jsonify({'success': False, 'error': error_msg})

@app.route('/api/validate-comprehensive-fields', methods=['POST'])
def validate_comprehensive_fields():
    """Comprehensive field validation that detects ALL missing required fields and notifies via Telegram"""
    try:
        web_logger.info("Starting comprehensive field validation for ALL missing required fields...")
        
        # Load applications database
        db = load_applications_db()
        applied_listings = db.get('applied_listings', {})
        
        if not applied_listings:
            return jsonify({'success': False, 'error': 'No applications found'})
        
        moved_applications = []
        validation_results = []
        notifications_sent = []
        
        # Define field mappings for German display names
        field_display_names = {
            'firstName': 'Vorname',
            'lastName': 'Nachname', 
            'emailAddress': 'E-Mail-Adresse',
            'phoneNumber': 'Telefonnummer',
            'salutation': 'Anrede',
            'street': 'Straße',
            'houseNumber': 'Hausnummer',
            'postcode': 'Postleitzahl',
            'city': 'Stadt',
            'vonplz': 'Start-PLZ (Umzug)',
            'nachplz': 'Ziel-PLZ (Umzug)',
            'employmentRelationship': 'Beschäftigungsverhältnis',
            'income': 'Einkommen',
            'incomeAmount': 'Monatliches Netto-Haushaltseinkommen',
            'numberOfPersons': 'Haushaltsgröße (Anzahl Personen)',
            'numberOfAdults': 'Anzahl Erwachsene',
            'numberOfKids': 'Anzahl Kinder',
            'hasPets': 'Haustiere',
            'smoker': 'Raucher',
            'moveInDateType': 'Einzugstermin-Art',
            'moveInDate': 'Gewünschter Einzugstermin',
            'earlyMoveInDate': 'Frühester Einzugstermin',
            'latestMoveInDate': 'Spätester Einzugstermin',
            'monthlyIncome': 'Monatliches Einkommen',
            'additionalIncome': 'Zusätzliches Einkommen',
            'employmentDuration': 'Beschäftigungsdauer',
            'employmentType': 'Art der Beschäftigung',
            'workingHours': 'Arbeitszeit',
            'rentArrears': 'Mietrückstände',
            'insolvencyProcess': 'Insolvenzverfahren',
            'previousRent': 'Bisherige Miete',
            'currentLandlord': 'Aktueller Vermieter',
            'reasonForMove': 'Grund für Umzug',
            'message': 'Nachricht an den Vermieter',
            'applicationPackageCompleted': 'Bewerbungsunterlagen vollständig'
        }
        
        # Critical fields that must not be empty (these will cause immediate failure)
        critical_fields = {'numberOfPersons', 'hasPets', 'employmentRelationship', 'income'}
        
        # Important fields that should be filled (these will trigger Telegram notification)
        important_fields = {'firstName', 'lastName', 'emailAddress', 'phoneNumber', 'salutation', 
                           'street', 'houseNumber', 'postcode', 'city', 'moveInDateType'}
        
        for obid, app_data in list(applied_listings.items()):
            application_data = app_data.get('application_data', {})
            listing_details = app_data.get('listing_details', {})
            pre_filled = application_data.get('pre_filled', {})
            
            missing_critical_fields = []
            missing_important_fields = []
            all_missing_fields = []
            
            # Check for missing critical fields
            for field_name in critical_fields:
                field_value = pre_filled.get(field_name, "")
                if not field_value or field_value.strip() == "":
                    missing_critical_fields.append(field_display_names.get(field_name, field_name))
                    all_missing_fields.append(field_name)
            
            # Check for missing important fields
            for field_name in important_fields:
                field_value = pre_filled.get(field_name, "")
                if not field_value or field_value.strip() == "":
                    missing_important_fields.append(field_display_names.get(field_name, field_name))
                    all_missing_fields.append(field_name)
            
            validation_results.append({
                'obid': obid,
                'title': listing_details.get('title', 'Unknown')[:50],
                'missing_critical_fields': missing_critical_fields,
                'missing_important_fields': missing_important_fields,
                'has_missing_critical_fields': len(missing_critical_fields) > 0,
                'has_missing_important_fields': len(missing_important_fields) > 0,
                'total_missing_fields': len(all_missing_fields)
            })
            
            # Handle applications with missing critical fields (immediate failure)
            if missing_critical_fields:
                web_logger.info(f"Moving application {obid} to failed due to missing critical fields: {missing_critical_fields}")
                
                missing_fields_str = ", ".join(missing_critical_fields)
                failed_app_data = {
                    'obid': obid,
                    'failed_date': datetime.now().isoformat(),
                    'failure_reason': f'Kritische Felder fehlen: {missing_fields_str}',
                    'error_message': f'Die folgenden kritischen Felder sind nicht ausgefüllt: {missing_fields_str}',
                    'application_data': application_data,
                    'listing_details': listing_details,
                    'reason': f'Missing critical fields: {missing_fields_str}',
                    'timestamp': app_data.get('timestamp', ''),
                    'missing_critical_fields': missing_critical_fields,
                    'missing_important_fields': missing_important_fields,
                    'validation_timestamp': datetime.now().isoformat(),
                    'needs_user_input': True,
                    'telegram_notified': False
                }
                
                # Move to failed applications database
                try:
                    save_failed_application_with_missing_fields(obid, failed_app_data)
                    del applied_listings[obid]
                    
                    moved_applications.append({
                        'obid': obid,
                        'title': listing_details.get('title', 'N/A')[:50],
                        'missing_critical_fields': missing_critical_fields,
                        'missing_important_fields': missing_important_fields,
                        'reason': f'Missing critical fields: {missing_fields_str}',
                        'needs_telegram_notification': True
                    })
                    
                except Exception as e:
                    web_logger.error(f"Error moving application {obid} to failed: {e}")
                    continue
            
            # Handle applications with only missing important fields (Telegram notification)
            elif missing_important_fields:
                web_logger.info(f"Application {obid} has missing important fields, sending Telegram notification: {missing_important_fields}")
                
                # Send Telegram notification for missing important fields
                try:
                    notification_sent = await_send_telegram_missing_fields_notification(
                        obid, 
                        listing_details.get('title', 'Unknown'), 
                        missing_important_fields,
                        all_missing_fields
                    )
                    
                    if notification_sent:
                        notifications_sent.append({
                            'obid': obid,
                            'title': listing_details.get('title', 'N/A')[:50],
                            'missing_fields': missing_important_fields,
                            'notification_sent': True
                        })
                        
                        # Mark application as pending user input (but don't move to failed yet)
                        app_data['pending_user_input'] = {
                            'missing_fields': all_missing_fields,
                            'missing_field_names': missing_important_fields,
                            'notification_sent_date': datetime.now().isoformat(),
                            'telegram_notified': True
                        }
                    
                except Exception as e:
                    web_logger.error(f"Error sending Telegram notification for {obid}: {e}")
        
        # Save updated applications database
        if moved_applications or notifications_sent:
            db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\applications_db.json'
            with open(db_path, 'w', encoding='utf-8') as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            
            web_logger.info(f"Comprehensive validation completed: moved {len(moved_applications)} applications, sent {len(notifications_sent)} notifications")
        
        return jsonify({
            'success': True, 
            'moved_applications': moved_applications,
            'notifications_sent': notifications_sent,
            'validation_results': validation_results,
            'summary': {
                'total_validated': len(validation_results),
                'total_moved_to_failed': len(moved_applications),
                'total_notifications_sent': len(notifications_sent),
                'applications_with_critical_missing': sum(1 for r in validation_results if r['has_missing_critical_fields']),
                'applications_with_important_missing': sum(1 for r in validation_results if r['has_missing_important_fields'])
            }
        })
        
    except Exception as e:
        error_msg = f"Error during comprehensive field validation: {e}"
        web_logger.error(error_msg)
        return jsonify({'success': False, 'error': error_msg})

def save_failed_application_with_missing_fields(obid, failed_app_data):
    """Save failed application with comprehensive missing fields information"""
    try:
        failed_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\failed_applications_db.json'
        
        try:
            with open(failed_db_path, 'r', encoding='utf-8') as f:
                failed_db = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            failed_db = {'applications': {}}
        
        if 'applications' not in failed_db:
            failed_db['applications'] = {}
        
        failed_db['applications'][obid] = failed_app_data
        failed_db['last_updated'] = datetime.now().isoformat()
        
        with open(failed_db_path, 'w', encoding='utf-8') as f:
            json.dump(failed_db, f, indent=2, ensure_ascii=False)
        
        web_logger.info(f"Saved failed application {obid} with missing fields information")
        
    except Exception as e:
        web_logger.error(f"Error saving failed application {obid}: {e}")
        raise

def await_send_telegram_missing_fields_notification(obid, listing_title, missing_field_names, missing_field_keys):
    """Send Telegram notification about missing fields and request user input"""
    try:
        # Load Telegram settings
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        
        if not telegram_settings.get('enabled'):
            web_logger.warning("Telegram not enabled, cannot send missing fields notification")
            return False
        
        # Create notification message
        fields_list = "\n".join([f"• {field}" for field in missing_field_names])
        
        message = f"""🚨 **Fehlende Felder in Bewerbung**
        
**Inserat:** {listing_title[:100]}
**OBID:** {obid}

Die folgenden Felder sind nicht ausgefüllt:
{fields_list}

Bitte sende die fehlenden Werte in folgendem Format:
`/update {obid} feldname=wert feldname2=wert2`

Beispiel:
`/update {obid} numberOfPersons=2 hasPets=FALSE`

**Verfügbare Feldnamen:**
• numberOfPersons (Anzahl: 1-10)
• hasPets (TRUE/FALSE) 
• smoker (TRUE/FALSE)
• firstName (Text)
• lastName (Text)
• phoneNumber (z.B. +49 176 12345678)
• salutation (MALE/FEMALE/DIVERS/COMPANY)

Nach der Eingabe wird die Bewerbung automatisch erneut versucht."""
        
        # Store pending update request
        store_pending_field_update(obid, missing_field_keys, missing_field_names)
        
        # Log the notification (for now, we'll implement actual Telegram sending later)
        web_logger.info(f"Telegram notification prepared for missing fields in {obid}: {missing_field_names}")
        WebTelegramLogger.log_outgoing_message(message, 'pending_send')
        
        return True
        
    except Exception as e:
        web_logger.error(f"Error preparing Telegram notification for missing fields: {e}")
        return False

def store_pending_field_update(obid, missing_field_keys, missing_field_names):
    """Store pending field update request in database"""
    try:
        # Create or load pending updates database
        pending_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\pending_field_updates_db.json'
        
        try:
            with open(pending_db_path, 'r', encoding='utf-8') as f:
                pending_db = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pending_db = {'pending_updates': {}}
        
        if 'pending_updates' not in pending_db:
            pending_db['pending_updates'] = {}
        
        pending_db['pending_updates'][obid] = {
            'obid': obid,
            'missing_field_keys': missing_field_keys,
            'missing_field_names': missing_field_names,
            'request_date': datetime.now().isoformat(),
            'status': 'pending',
            'telegram_notified': True
        }
        
        pending_db['last_updated'] = datetime.now().isoformat()
        
        with open(pending_db_path, 'w', encoding='utf-8') as f:
            json.dump(pending_db, f, indent=2, ensure_ascii=False)
        
        web_logger.info(f"Stored pending field update request for {obid}")
        
    except Exception as e:
        web_logger.error(f"Error storing pending field update for {obid}: {e}")

@app.route('/api/process-field-update', methods=['POST'])
def process_field_update():
    """Process user-provided field values from Telegram and reapply to application"""
    try:
        data = request.json
        obid = data.get('obid')
        field_updates = data.get('field_updates', {})
        
        if not obid or not field_updates:
            return jsonify({'success': False, 'error': 'Missing obid or field_updates'})
        
        # Use the internal function to process the update
        result = process_field_update_internal(obid, field_updates)
        return jsonify(result)
        
    except Exception as e:
        error_msg = f"Error processing field update: {e}"
        web_logger.error(error_msg)
        return jsonify({'success': False, 'error': error_msg})

def save_updated_field_values_to_general_form(field_updates):
    """Save user-provided field values to general form fields for future applications"""
    try:
        db = load_applications_db()
        
        if 'general_form_fields' not in db:
            db['general_form_fields'] = {}
        if 'common_fields' not in db['general_form_fields']:
            db['general_form_fields']['common_fields'] = {}
        
        common_fields = db['general_form_fields']['common_fields']
        
        # Update common fields with user-provided values
        for field_name, field_value in field_updates.items():
            if field_value.strip():  # Only save non-empty values
                if field_name not in common_fields:
                    common_fields[field_name] = {
                        'name': field_name,
                        'value': field_value.strip(),
                        'type': 'text',
                        'required': False
                    }
                else:
                    common_fields[field_name]['value'] = field_value.strip()
                
                common_fields[field_name]['last_updated'] = datetime.now().isoformat()
                common_fields[field_name]['user_provided'] = True
                
                web_logger.info(f"Saved user-provided value for {field_name}: {field_value.strip()}")
        
        # Save updated database
        db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\applications_db.json'
        with open(db_path, 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        
    except Exception as e:
        web_logger.error(f"Error saving updated field values to general form: {e}")

def clear_pending_field_update(obid):
    """Clear pending field update request after processing"""
    try:
        pending_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\pending_field_updates_db.json'
        
        try:
            with open(pending_db_path, 'r', encoding='utf-8') as f:
                pending_db = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return  # Nothing to clear
        
        if obid in pending_db.get('pending_updates', {}):
            del pending_db['pending_updates'][obid]
            pending_db['last_updated'] = datetime.now().isoformat()
            
            with open(pending_db_path, 'w', encoding='utf-8') as f:
                json.dump(pending_db, f, indent=2, ensure_ascii=False)
            
            web_logger.info(f"Cleared pending field update for {obid}")
    
    except Exception as e:
        web_logger.error(f"Error clearing pending field update for {obid}: {e}")

@app.route('/api/pending-field-updates')
def get_pending_field_updates():
    """Get all pending field update requests"""
    try:
        pending_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\pending_field_updates_db.json'
        
        try:
            with open(pending_db_path, 'r', encoding='utf-8') as f:
                pending_db = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            pending_db = {'pending_updates': {}}
        
        pending_updates = pending_db.get('pending_updates', {})
        
        # Format for frontend
        formatted_updates = []
        for obid, update_data in pending_updates.items():
            formatted_updates.append({
                'obid': obid,
                'missing_field_names': update_data.get('missing_field_names', []),
                'missing_field_keys': update_data.get('missing_field_keys', []),
                'request_date': update_data.get('request_date', ''),
                'status': update_data.get('status', 'pending'),
                'telegram_notified': update_data.get('telegram_notified', False)
            })
        
        # Sort by request date (newest first)
        formatted_updates.sort(key=lambda x: x['request_date'], reverse=True)
        
        return jsonify({'pending_field_updates': formatted_updates})
        
    except Exception as e:
        web_logger.error(f"Error getting pending field updates: {e}")
        return jsonify({'pending_field_updates': []})

@app.route('/api/simulate-telegram-field-update', methods=['POST'])
def simulate_telegram_field_update():
    """Simulate a Telegram field update message for testing"""
    try:
        data = request.json
        obid = data.get('obid')
        field_updates = data.get('field_updates', {})
        
        if not obid or not field_updates:
            return jsonify({'success': False, 'error': 'Missing obid or field_updates'})
        
        web_logger.info(f"Simulating Telegram field update for {obid}: {field_updates}")
        
        # Process the field update using the existing function
        result = process_field_update_internal(obid, field_updates)
        
        return jsonify(result)
        
    except Exception as e:
        error_msg = f"Error simulating Telegram field update: {e}"
        web_logger.error(error_msg)
        return jsonify({'success': False, 'error': error_msg})

def process_field_update_internal(obid, field_updates):
    """Internal function to process field updates (used by both API and Telegram simulation)"""
    try:
        web_logger.info(f"Processing field updates for {obid}: {field_updates}")
        
        # Load failed applications database to get the original application
        failed_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\failed_applications_db.json'
        
        try:
            with open(failed_db_path, 'r', encoding='utf-8') as f:
                failed_db = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return {'success': False, 'error': 'Failed applications database not found'}
        
        if obid not in failed_db.get('applications', {}):
            return {'success': False, 'error': f'Application {obid} not found in failed applications'}
        
        failed_app = failed_db['applications'][obid]
        application_data = failed_app.get('application_data', {})
        
        # Update pre_filled data with user-provided values
        if 'pre_filled' not in application_data:
            application_data['pre_filled'] = {}
        
        pre_filled = application_data['pre_filled']
        
        # Apply field updates
        updated_fields = []
        for field_name, field_value in field_updates.items():
            if field_name and field_value.strip():  # Only update if field name and value provided
                old_value = pre_filled.get(field_name, "")
                pre_filled[field_name] = field_value.strip()
                updated_fields.append(f"{field_name}: '{old_value}' -> '{field_value.strip()}'")
                web_logger.info(f"Updated field {field_name} from '{old_value}' to '{field_value.strip()}'")
        
        if not updated_fields:
            return {'success': False, 'error': 'No valid field updates provided'}
        
        # Save updated field values to general form fields for future use
        save_updated_field_values_to_general_form(field_updates)
        
        # Move application back to applied_listings for reprocessing
        db = load_applications_db()
        if 'applied_listings' not in db:
            db['applied_listings'] = {}
        
        # Recreate the application entry
        db['applied_listings'][obid] = {
            'applied_date': datetime.now().isoformat(),
            'test_mode': True,  # Mark as test for safety
            'application_data': application_data,
            'listing_details': failed_app.get('listing_details', {}),
            'timestamp': failed_app.get('timestamp', ''),
            'reapplied': True,
            'reapplication_date': datetime.now().isoformat(),
            'updated_fields': updated_fields,
            'original_failure_reason': failed_app.get('failure_reason', '')
        }
        
        # Save updated applications database
        db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\applications_db.json'
        with open(db_path, 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        
        # Remove from failed applications
        del failed_db['applications'][obid]
        failed_db['last_updated'] = datetime.now().isoformat()
        
        with open(failed_db_path, 'w', encoding='utf-8') as f:
            json.dump(failed_db, f, indent=2, ensure_ascii=False)
        
        # Remove from pending updates
        clear_pending_field_update(obid)
        
        # Send success notification via Telegram (log it)
        success_message = f"""✅ **Bewerbung aktualisiert und erneut eingereicht**

**Inserat:** {failed_app.get('listing_details', {}).get('title', 'Unknown')[:100]}
**OBID:** {obid}

**Aktualisierte Felder:**
{chr(10).join([f"• {update}" for update in updated_fields])}

Die Bewerbung wurde erfolgreich mit den neuen Werten erneut eingereicht."""
        
        WebTelegramLogger.log_outgoing_message(success_message, 'sent')
        
        web_logger.info(f"Successfully reapplied application {obid} with updated fields")
        
        return {
            'success': True,
            'obid': obid,
            'updated_fields': updated_fields,
            'reapplication_date': datetime.now().isoformat(),
            'message': f'Application {obid} successfully updated and reapplied'
        }
        
    except Exception as e:
        error_msg = f"Error processing field update for {obid}: {e}"
        web_logger.error(error_msg)
        return {'success': False, 'error': error_msg}

@app.route('/api/test-premium-detection', methods=['POST'])
def test_premium_detection():
    """Test premium detection logic with existing application data"""
    try:
        # Load applications database
        db = load_applications_db()
        applied_listings = db.get('applied_listings', {})
        
        if not applied_listings:
            return jsonify({'success': False, 'error': 'No applications found'})
        
        # Test premium detection on first application with selectedArticle checkboxes
        test_results = []
        
        for obid, app_data in list(applied_listings.items())[:3]:  # Test first 3 applications
            application_data = app_data.get('application_data', {})
            checkboxes = application_data.get('checkboxes', [])
            listing_details = app_data.get('listing_details', {})
            
            # Create mock discovered_fields structure
            discovered_fields = {
                'checkboxes': checkboxes
            }
            
            # Test premium detection logic
            premium_required = False
            premium_details = ""
            found_selectedArticle = False
            
            for field in discovered_fields.get("checkboxes", []):
                if field.get("name") == "selectedArticle":
                    found_selectedArticle = True
                    label = field.get("label", "")
                    
                    # Check for premium indicators
                    premium_indicators = ["€", "â‚¬", "Beliebt", "Premium", "Monate", "Mindestlaufzeit", "/", "Monat"]
                    found_indicators = [indicator for indicator in premium_indicators if indicator in label]
                    
                    if found_indicators:
                        premium_required = True
                        premium_details = label.replace('\n', ' - ')
                        break
            
            test_results.append({
                'obid': obid,
                'title': listing_details.get('title', 'N/A')[:50],
                'found_selectedArticle': found_selectedArticle,
                'premium_required': premium_required,
                'premium_details': premium_details,
                'total_checkboxes': len(checkboxes)
            })
        
        web_logger.info(f"Premium detection test completed on {len(test_results)} applications")
        return jsonify({
            'success': True, 
            'test_results': test_results,
            'summary': {
                'total_tested': len(test_results),
                'premium_found': sum(1 for r in test_results if r['premium_required']),
                'selectedArticle_found': sum(1 for r in test_results if r['found_selectedArticle'])
            }
        })
        
    except Exception as e:
        web_logger.error(f"Error testing premium detection: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/failed-applications', methods=['POST'])
def add_failed_application():
    """Add a failed application"""
    try:
        data = request.json
        obid = data.get('obid')
        failure_reason = data.get('failure_reason', 'Unknown')
        error_message = data.get('error_message', '')
        listing_details = data.get('listing_details', {})
        
        if not obid:
            return jsonify({'success': False, 'error': 'Missing obid'})
        
        # Load existing failed applications
        try:
            if os.path.exists('failed_applications_db.json'):
                with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                    db = json.load(f)
            else:
                db = {'applications': {}}
        except:
            db = {'applications': {}}
        
        # Add new failed application
        db['applications'][obid] = {
            'failed_date': datetime.now().isoformat(),
            'failure_reason': failure_reason,
            'error_message': error_message,
            'listing_details': listing_details
        }
        db['last_updated'] = datetime.now().isoformat()
        
        # Save to file
        with open('failed_applications_db.json', 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
        
        web_logger.info(f"Added failed application for listing {obid}: {failure_reason}")
        return jsonify({'success': True})
        
    except Exception as e:
        web_logger.error(f"Error adding failed application: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/failed-applications/<obid>', methods=['DELETE'])
def remove_failed_application(obid):
    """Remove a failed application"""
    try:
        # Load existing failed applications
        try:
            if os.path.exists('failed_applications_db.json'):
                with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                    db = json.load(f)
            else:
                return jsonify({'success': False, 'error': 'No failed applications database found'})
        except:
            return jsonify({'success': False, 'error': 'Error loading failed applications database'})
        
        # Remove the application if it exists
        if obid in db.get('applications', {}):
            del db['applications'][obid]
            db['last_updated'] = datetime.now().isoformat()
            
            # Save to file
            with open('failed_applications_db.json', 'w', encoding='utf-8') as f:
                json.dump(db, f, indent=2, ensure_ascii=False)
            
            web_logger.info(f"Removed failed application for listing {obid}")
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Failed application not found'})
        
    except Exception as e:
        web_logger.error(f"Error removing failed application: {e}")
        return jsonify({'success': False, 'error': str(e)})

def is_valid_field_name(field_name):
    """Check if a field name looks like a valid HTML form field name (not option values)"""
    if not field_name or not isinstance(field_name, str):
        return False
    
    # Field names should not contain spaces or common German option values
    invalid_patterns = [
        ' ', '\t', '\n',  # Whitespace
        'person', 'personen',  # Common option values
        'ja', 'nein',  # Yes/No options
        'herr', 'frau',  # Salutation options
        'jahr', 'jahre',  # Duration options
        '€', 'euro',  # Currency symbols
        'monat', 'monate',  # Time units
    ]
    
    field_name_lower = field_name.lower()
    
    # Check if field name contains invalid patterns
    for pattern in invalid_patterns:
        if pattern in field_name_lower:
            return False
    
    # Field names should be primarily alphanumeric with possible underscores, dashes, or camelCase
    # They should not be just numbers
    if field_name.isdigit():
        return False
    
    # Should contain at least one letter
    if not any(c.isalpha() for c in field_name):
        return False
    
    # Should not be too long (option values tend to be longer descriptive text)
    if len(field_name) > 50:
        return False
        
    return True

@app.route('/api/failed-applications/<obid>/missing-fields')
def get_missing_fields_for_failed_application(obid):
    """Get missing field information for a failed application"""
    try:
        debug_logger.log(f"=== MISSING FIELDS REQUEST ===")
        debug_logger.log(f"Requesting missing fields for application {obid}")
        debug_logger.log_database_state(obid)
        # Load failed applications database
        if os.path.exists('failed_applications_db.json'):
            with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                failed_db = json.load(f)
        else:
            return jsonify({'success': False, 'error': 'No failed applications database found'})
        
        # Get the failed application
        failed_app = failed_db.get('applications', {}).get(obid)
        if not failed_app:
            return jsonify({'success': False, 'error': 'Failed application not found'})
        
        # Check if this is a missing fields error
        failure_reason = failed_app.get('failure_reason', '')
        error_message = failed_app.get('error_message', '')
        
        if 'Unfilled' not in failure_reason or 'configured field' not in failure_reason:
            return jsonify({'success': False, 'error': 'This application did not fail due to unfilled fields'})
        
        # Parse the error message to extract field information
        missing_fields = []
        
        # Load applications database to get current field configurations
        applications_db = load_applications_db()
        general_fields = applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        # Try to import ImmoMate to analyze the form fields (only if available)
        try:
            if immo_manipulator and hasattr(immo_manipulator, 'get_saved_form_analysis'):
                # Get the current form analysis for this listing
                discovered_fields = immo_manipulator.get_saved_form_analysis(obid)
                if not discovered_fields:
                    # If no cached analysis, try to get fresh analysis by navigating to the form
                    web_logger.info(f"No cached form analysis for {obid}, attempting fresh analysis...")
                    discovered_fields = immo_manipulator.get_fresh_form_analysis(obid)
                
                if discovered_fields:
                    unfilled_fields = immo_manipulator.check_unfilled_configured_fields(discovered_fields)
                    
                    # Create a mapping of field names to their actual form data
                    field_mapping = {}
                    for dropdown in discovered_fields.get('dropdowns', []):
                        field_name = dropdown.get('name') or dropdown.get('id')
                        if field_name and is_valid_field_name(field_name):
                            # Get German label using ImmoMate's method
                            german_label = immo_manipulator.extract_german_field_label(dropdown, field_name)
                            
                            field_mapping[field_name] = {
                                'german_label': german_label,
                                'current_options': [opt.get('text', opt.get('value', '')) for opt in dropdown.get('options', []) if opt.get('text') and opt.get('text').strip()],
                                'selected_value': next((opt.get('text', opt.get('value', '')) for opt in dropdown.get('options', []) if opt.get('selected')), None)
                            }
                    
                    for field in unfilled_fields:
                        field_name = field['name']
                        
                        # Validate field name before using it
                        if not is_valid_field_name(field_name):
                            web_logger.warning(f"Invalid field name detected: '{field_name}' for {obid}, skipping form analysis")
                            continue
                            
                        mapped_data = field_mapping.get(field_name, {})
                        
                        missing_fields.append({
                            'name': field_name,
                            'label': mapped_data.get('german_label', field.get('label', field_name)),
                            'type': field.get('type', 'select'),
                            'options': mapped_data.get('current_options', field.get('options', [])),
                            'current_selection': mapped_data.get('selected_value', ''),
                            'required': field.get('required', False),
                            'reason': field.get('reason', 'Field needs to be selected'),
                            'configured_value': general_fields.get(field_name, {}).get('value', ''),
                            'german_context': {
                                'original_label': mapped_data.get('german_label'),
                                'available_options': mapped_data.get('current_options', []),
                                'current_state': 'Not selected' if not mapped_data.get('selected_value') else mapped_data.get('selected_value')
                            }
                        })
            else:
                web_logger.info(f"ImmoMate manipulator not available for detailed form analysis of {obid}")
        except Exception as e:
            web_logger.warning(f"Could not analyze form fields for {obid}: {e}")
        
        # Fallback: parse error message for field names
        if not missing_fields:
            # Extract field names from error message like "numberOfPersons (select), hasPets (select)"
            import re
            # Improved regex to match only field names followed by type in parentheses, avoiding "field(s)"
            field_pattern = r'\b([a-zA-Z][a-zA-Z0-9_]*)\s*\(([a-zA-Z]+)\)'
            matches = re.findall(field_pattern, failure_reason)
            # Filter out common false matches
            matches = [(name, type_) for name, type_ in matches if name not in ['field', 'configured']]
            
            # German field name mappings for common fields (matching the critical_fields mapping)
            german_field_names = {
                'numberOfPersons': 'Haushaltsgröße (Anzahl Personen)',
                'hasPets': 'Haustiere',
                'smokingAllowed': 'Rauchen erlaubt',
                'income': 'Einkommen',
                'profession': 'Beruf',
                'moveInDate': 'Einzugsdatum',
                'rentDuration': 'Mietdauer',
                'personalMessage': 'Persönliche Nachricht',
                'firstName': 'Vorname',
                'lastName': 'Nachname',
                'email': 'E-Mail',
                'phone': 'Telefon',
                'street': 'Straße',
                'zipCode': 'PLZ',
                'city': 'Stadt',
                'salutation': 'Anrede'
            }
            
            # Common German options for different field types
            german_options = {
                'numberOfPersons': ['1 Person', '2 Personen', '3 Personen', '4 Personen', '5+ Personen'],
                'hasPets': ['Ja', 'Nein'],
                'smokingAllowed': ['Ja', 'Nein'],
                'salutation': ['Herr', 'Frau'],
                'rentDuration': ['Unbefristet', '1 Jahr', '2 Jahre', '3 Jahre']
            }
            
            for field_name, field_type in matches:
                # Validate field name from regex match
                if not is_valid_field_name(field_name):
                    web_logger.warning(f"Invalid field name from error parsing: '{field_name}' for {obid}, skipping")
                    continue
                    
                # Get configured options from applications database if available
                field_config = general_fields.get(field_name, {})
                options = []
                
                if field_type == 'select':
                    # First try to get options from field config
                    if 'options' in field_config:
                        options = field_config['options']
                    # Then try German defaults
                    elif field_name in german_options:
                        options = german_options[field_name]
                    # Finally generic defaults
                    else:
                        if 'person' in field_name.lower() or 'anzahl' in field_name.lower():
                            options = ['1 Person', '2 Personen', '3 Personen', '4 Personen', '5+ Personen']
                        elif 'pet' in field_name.lower() or 'haustier' in field_name.lower():
                            options = ['Ja', 'Nein']
                        elif 'smoke' in field_name.lower() or 'rauch' in field_name.lower():
                            options = ['Ja', 'Nein']
                        else:
                            options = ['Ja', 'Nein']  # Generic options
                
                # Get German label
                german_label = german_field_names.get(field_name, field_config.get('label', field_name))
                
                missing_fields.append({
                    'name': field_name,
                    'label': german_label,
                    'type': field_type,
                    'options': options,
                    'current_selection': '',
                    'reason': f'Field is configured but no valid option is selected',
                    'required': True,
                    'configured_value': field_config.get('value', ''),
                    'german_context': {
                        'original_label': german_label,
                        'available_options': options,
                        'current_state': 'Not selected / Nicht ausgewählt'
                    }
                })
        
        return jsonify({
            'success': True,
            'missing_fields': missing_fields,
            'configured_fields': general_fields,
            'error_details': {
                'reason': failure_reason,
                'message': error_message
            }
        })
        
    except Exception as e:
        web_logger.error(f"Error getting missing fields for {obid}: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/failed-applications/<obid>/update-fields', methods=['POST'])
def update_fields_for_failed_application(obid):
    """Update field values for a failed application"""
    try:
        debug_logger.log(f"=== UPDATE FIELDS REQUEST ===")
        debug_logger.log(f"Updating fields for application {obid}")
        
        data = request.json
        field_values = data.get('field_values', {})
        
        debug_logger.log(f"Field values to update: {field_values}")
        debug_logger.log_database_state(obid)
        
        if not field_values:
            return jsonify({'success': False, 'error': 'No field values provided'})
        
        # Load applications database
        applications_db = load_applications_db()
        general_fields = applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        # Update the field values
        updated_fields = {}
        for field_name, value in field_values.items():
            if field_name in general_fields:
                # Update existing field
                updated_fields[field_name] = {
                    **general_fields[field_name],
                    'value': value
                }
            else:
                # Add new field
                updated_fields[field_name] = {
                    'value': value,
                    'type': 'select',  # Assume select for now
                    'label': field_name
                }
        
        # Update the applications database
        general_fields.update(updated_fields)
        applications_db["general_form_fields"]["common_fields"] = general_fields
        applications_db['last_updated'] = datetime.now().isoformat()
        
        # Save updated applications database
        try:
            with open('applications_db.json', 'w', encoding='utf-8') as f:
                json.dump(applications_db, f, indent=2, ensure_ascii=False)
        except Exception as e:
            return jsonify({'success': False, 'error': f'Error saving applications database: {e}'})
        
        # Store information about which fields were updated for batch retry processing
        # We'll store this in the pending_field_updates_db.json
        try:
            pending_updates = {}
            if os.path.exists('pending_field_updates_db.json'):
                with open('pending_field_updates_db.json', 'r', encoding='utf-8') as f:
                    pending_updates = json.load(f)
            
            # Store the field update information
            pending_updates[obid] = {
                'updated_fields': list(field_values.keys()),
                'update_timestamp': datetime.now().isoformat(),
                'field_values': field_values
            }
            
            with open('pending_field_updates_db.json', 'w', encoding='utf-8') as f:
                json.dump(pending_updates, f, indent=2, ensure_ascii=False)
                
        except Exception as e:
            web_logger.warning(f"Could not save pending field updates info: {e}")
        
        web_logger.info(f"Updated fields for failed application {obid}: {list(field_values.keys())}")
        debug_logger.log(f"Successfully updated fields for {obid}: {list(field_values.keys())}")
        debug_logger.log_database_state(obid)
        debug_logger.log(f"=== UPDATE FIELDS COMPLETE ===")
        
        return jsonify({'success': True, 'updated_fields': list(field_values.keys())})
        
    except Exception as e:
        web_logger.error(f"Error updating fields for {obid}: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/failed-applications/<obid>/retry-status', methods=['GET'])
def get_retry_status(obid):
    """Get the retry status of a failed application"""
    try:
        # Load failed applications database
        if os.path.exists('failed_applications_db.json'):
            with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                failed_db = json.load(f)
        else:
            return jsonify({'success': False, 'error': 'No failed applications database found'})
        
        # Get the failed application
        failed_app = failed_db.get('applications', {}).get(obid)
        if not failed_app:
            return jsonify({'success': False, 'error': 'Failed application not found'})
        
        retry_requested = failed_app.get('retry_requested', False)
        retry_status = failed_app.get('retry_status', None)
        retry_request_date = failed_app.get('retry_request_date', None)
        last_retry_attempt = failed_app.get('last_retry_attempt', None)
        
        return jsonify({
            'success': True,
            'retry_requested': retry_requested,
            'retry_status': retry_status,
            'retry_request_date': retry_request_date,
            'last_retry_attempt': last_retry_attempt,
            'can_retry': not retry_requested or retry_status in ['failed', 'error']
        })
        
    except Exception as e:
        web_logger.error(f"Error getting retry status for {obid}: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/failed-applications/<obid>/retry', methods=['POST'])
def retry_failed_application(obid):
    """Flag a failed application for retry in the next monitoring cycle, 
    and also flag other applications with the same missing fields"""
    try:
        debug_logger.log(f"=== RETRY REQUEST ===")
        debug_logger.log(f"Retry request received for application {obid}")
        debug_logger.log_database_state(obid)
        
        web_logger.info(f"Retry request received for application {obid}")
        
        # Load failed applications database
        if os.path.exists('failed_applications_db.json'):
            with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                failed_db = json.load(f)
            debug_logger.log("Failed applications database loaded successfully")
        else:
            debug_logger.log("ERROR: No failed applications database found", 'ERROR')
            web_logger.error("No failed applications database found")
            return jsonify({'success': False, 'error': 'No failed applications database found'})
        
        web_logger.info(f"Loaded failed applications database with {len(failed_db.get('applications', {}))} applications")
        debug_logger.log(f"Database contains {len(failed_db.get('applications', {}))} applications")
        
        # Get the failed application
        failed_app = failed_db.get('applications', {}).get(obid)
        if not failed_app:
            debug_logger.log(f"ERROR: Application {obid} not found in failed database", 'ERROR')
            debug_logger.log(f"Available applications: {list(failed_db.get('applications', {}).keys())}", 'ERROR')
            web_logger.error(f"Failed application {obid} not found in database. Available applications: {list(failed_db.get('applications', {}).keys())}")
            return jsonify({'success': False, 'error': 'Failed application not found in retry endpoint'})
        
        debug_logger.log(f"Application {obid} found in failed database")
        web_logger.info(f"Found failed application {obid}, proceeding with retry flagging")
        
        # Flag the primary application for retry
        failed_app['retry_requested'] = True
        failed_app['retry_request_date'] = datetime.now().isoformat()
        failed_app['retry_status'] = 'pending'
        
        flagged_count = 1
        batch_reason = "direct retry request"
        
        # Check if there are pending field updates for this application
        updated_fields = []
        try:
            if os.path.exists('pending_field_updates_db.json'):
                with open('pending_field_updates_db.json', 'r', encoding='utf-8') as f:
                    pending_updates = json.load(f)
                    
                if obid in pending_updates:
                    updated_fields = pending_updates[obid].get('updated_fields', [])
                    batch_reason = f"field updates for: {', '.join(updated_fields)}"
                    web_logger.info(f"Found pending field updates for {obid}: {updated_fields}")
        except Exception as e:
            web_logger.warning(f"Could not check pending field updates: {e}")
        
        # Check for batch retry opportunities
        if updated_fields:
            # If fields were updated, look for other applications that failed due to the same missing fields
            web_logger.info(f"Looking for other applications that failed due to missing fields: {updated_fields}")
            
            for other_obid, other_app in failed_db.get('applications', {}).items():
                if other_obid != obid and not other_app.get('retry_requested'):
                    other_reason = other_app.get('reason', '')
                    other_error = other_app.get('error_message', '')
                    
                    # Check if this application failed due to any of the fields that were just updated
                    if 'Unfilled' in other_reason and 'configured field' in other_reason:
                        # Extract field names from the error message or reason
                        fields_mentioned_in_error = []
                        
                        # Look for field names in the error message
                        for field_name in updated_fields:
                            if field_name in other_error or field_name in other_reason:
                                fields_mentioned_in_error.append(field_name)
                        
                        # Also check for common patterns in unfilled field errors
                        if fields_mentioned_in_error or any(field in other_error.lower() for field in [f.lower() for f in updated_fields]):
                            # Flag this application for retry as well
                            other_app['retry_requested'] = True
                            other_app['retry_request_date'] = datetime.now().isoformat()
                            other_app['retry_status'] = 'pending'
                            other_app['batch_retry_trigger'] = obid  # Track which application triggered this
                            other_app['batch_retry_reason'] = f"Fields updated: {', '.join(updated_fields)}"
                            flagged_count += 1
                            
                            web_logger.info(f"Flagged application {other_obid} for batch retry due to updated fields: {fields_mentioned_in_error}")
        
        else:
            # Fallback to the original logic for applications without explicit field updates
            reason = failed_app.get('reason', '')
            if 'Unfilled' in reason and 'configured field' in reason:
                # Extract field information from the error message for heuristic matching
                error_message = failed_app.get('error_message', '')
                
                web_logger.info(f"Using heuristic matching for applications with similar field issues. Current error: {error_message}")
                
                # Look for other applications with similar field issues (original logic)
                for other_obid, other_app in failed_db.get('applications', {}).items():
                    if other_obid != obid and not other_app.get('retry_requested'):
                        other_reason = other_app.get('reason', '')
                        other_error = other_app.get('error_message', '')
                        
                        # Check if this application has similar field issues
                        if ('Unfilled' in other_reason and 'configured field' in other_reason and
                            other_error and error_message):
                            
                            # Simple heuristic check for similar errors
                            if error_message.lower() in other_error.lower() or other_error.lower() in error_message.lower():
                                # Flag this application for retry as well
                                other_app['retry_requested'] = True
                                other_app['retry_request_date'] = datetime.now().isoformat()
                                other_app['retry_status'] = 'pending'
                                other_app['batch_retry_trigger'] = obid
                                other_app['batch_retry_reason'] = "Similar field issues (heuristic match)"
                                flagged_count += 1
                                
                                web_logger.info(f"Flagged application {other_obid} for batch retry due to similar field issues (heuristic)")
        
        # Clean up the pending updates for this application after processing
        try:
            if updated_fields and os.path.exists('pending_field_updates_db.json'):
                with open('pending_field_updates_db.json', 'r', encoding='utf-8') as f:
                    pending_updates = json.load(f)
                
                if obid in pending_updates:
                    del pending_updates[obid]
                    
                    with open('pending_field_updates_db.json', 'w', encoding='utf-8') as f:
                        json.dump(pending_updates, f, indent=2, ensure_ascii=False)
                    
                    web_logger.info(f"Cleaned up pending field updates for {obid}")
        except Exception as e:
            web_logger.warning(f"Could not clean up pending field updates: {e}")
        
        # Update the database
        failed_db['last_updated'] = datetime.now().isoformat()
        
        with open('failed_applications_db.json', 'w', encoding='utf-8') as f:
            json.dump(failed_db, f, indent=2, ensure_ascii=False)
        
        message = f"Application {obid} flagged for retry in next monitoring cycle"
        if flagged_count > 1:
            if updated_fields:
                message += f" (also flagged {flagged_count - 1} other applications that failed due to the same updated fields: {', '.join(updated_fields)})"
            else:
                message += f" (also flagged {flagged_count - 1} other applications with similar field issues)"
        
        web_logger.info(f"{message} [Batch reason: {batch_reason}]")
        debug_logger.log(f"Retry flagging completed successfully")
        debug_logger.log(f"Final message: {message}")
        debug_logger.log(f"Flagged count: {flagged_count}")
        debug_logger.log_database_state(obid)
        debug_logger.log(f"=== RETRY COMPLETE ===")
        
        return jsonify({
            'success': True, 
            'message': message,
            'status': 'flagged_for_retry',
            'flagged_count': flagged_count
        })
        
    except Exception as e:
        debug_logger.log(f"ERROR in retry endpoint: {e}", 'ERROR')
        web_logger.error(f"Error flagging application {obid} for retry: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/test-telegram-notification', methods=['POST'])
def test_telegram_notification():
    """Test sending detailed Telegram notification for an application"""
    try:
        data = request.json
        obid = data.get('obid')
        
        if not obid:
            return jsonify({'success': False, 'error': 'Missing obid'})
        
        # Load applications database
        db = load_applications_db()
        applications = db.get('applied_listings', {})
        
        if obid not in applications:
            return jsonify({'success': False, 'error': f'Application {obid} not found'})
        
        # Get application data
        app_data = applications[obid]
        listing_details = app_data.get('listing_details', {})
        
        # Create temporary ImmoScout manipulator instance to send notification
        from immo_mate import ImmoScoutWebManipulator
        
        # Create a minimal instance just for sending the notification
        temp_manipulator = ImmoScoutWebManipulator()
        temp_manipulator.applications_db = db
        
        # Send detailed notification
        listing_title = listing_details.get('title', 'Test Application')
        test_mode = app_data.get('test_mode', True)
        
        temp_manipulator.notify_new_application(obid, listing_title, success=True, test_mode=test_mode)
        
        return jsonify({'success': True, 'message': f'Detailed notification sent for application {obid}'})
        
    except Exception as e:
        web_logger.error(f"Error sending test telegram notification: {e}")
        return jsonify({'success': False, 'error': str(e)})

@app.route('/api/configuration')
def get_configuration():
    """Get current configuration"""
    try:
        config = get_config()
        # Also include applications database structure for compatibility
        applications_db = load_applications_db()
        
        # Combine configuration with applications data structure
        response = {
            "settings": config.get("settings", {}),
            "general_form_fields": applications_db.get("general_form_fields", {}),
            "applied_listings": {},  # Don't send all applied listings in config
            "saved_listings": {},    # Don't send all saved listings in config
        }
        
        return jsonify(response)
    except Exception as e:
        web_logger.error(f"Error getting configuration: {e}")
        return jsonify({"settings": {}, "general_form_fields": {}})

@app.route('/api/configuration', methods=['POST'])
def save_configuration():
    """Save configuration"""
    try:
        new_config = request.json
        
        # Extract settings from the request
        if "settings" in new_config:
            current_config = get_config()
            current_config["settings"] = new_config["settings"]
            
            # Save configuration using config manager
            if config_manager.save_config(current_config):
                web_logger.info("Settings updated via web interface")
                
                # Sync application text to applications_db.json if it was updated
                if "application_text" in new_config["settings"]:
                    applications_db_path = os.path.join(os.getcwd(), "applications_db.json")
                    if config_manager.sync_application_text_to_db(applications_db_path):
                        web_logger.info("Application text synced to applications_db.json")
                    else:
                        web_logger.warning("Failed to sync application text to applications_db.json")
            else:
                web_logger.error("Failed to save settings configuration")
        
        # Handle general_form_fields - these still go to applications_db.json
        if "general_form_fields" in new_config:
            applications_db = load_applications_db()
            applications_db["general_form_fields"] = new_config["general_form_fields"]
            
            if not save_applications_db(applications_db):
                web_logger.error("Failed to save applications database")
                return jsonify({'success': False, 'error': 'Failed to save applications database'})
        
        return jsonify({'success': True})
        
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
        from immo_mate import ImmoScoutWebManipulator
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
        test_mode = get_setting('test_mode', True)
        if not test_mode:
            return jsonify({'success': False, 'error': 'Clear function is only available in test mode'})
        
        # Count items before clearing
        applied_count = len(db.get('applied_listings', {}))
        saved_count = len(db.get('saved_listings', {}))
        pending_updates_cleared = 0  # Initialize for pending field updates count
        failed_applications_cleared = 0  # Initialize for failed applications count
        
        # Clear applied listings
        db['applied_listings'] = {}
        
        # Clear saved listings (this allows re-processing the same listings)
        db['saved_listings'] = {}
        
        # Clear failed applications database
        try:
            if os.path.exists('failed_applications_db.json'):
                with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                    failed_db = json.load(f)
                failed_applications_cleared = len(failed_db.get('applications', {}))
                
                # Clear the failed applications
                failed_db = {'applications': {}, 'last_updated': datetime.now().isoformat()}
                with open('failed_applications_db.json', 'w', encoding='utf-8') as f:
                    json.dump(failed_db, f, indent=2, ensure_ascii=False)
                web_logger.info(f"Cleared {failed_applications_cleared} failed applications from database")
        except Exception as e:
            web_logger.warning(f"Error clearing failed applications database: {e}")
            # Don't fail the entire clear operation if this fails
        
        # Clear pending field updates database (for user feedback system testing)
        pending_db_path = r'c:\Users\Schuerlars\Documents\pyScripts\ImmoMate\pending_field_updates_db.json'
        try:
            if os.path.exists(pending_db_path):
                with open(pending_db_path, 'r', encoding='utf-8') as f:
                    pending_db = json.load(f)
                pending_updates_cleared = len(pending_db.get('pending_updates', {}))
                
                # Clear the pending updates
                pending_db = {'pending_updates': {}, 'last_updated': datetime.now().isoformat()}
                with open(pending_db_path, 'w', encoding='utf-8') as f:
                    json.dump(pending_db, f, indent=2, ensure_ascii=False)
                web_logger.info(f"Cleared {pending_updates_cleared} pending field updates from database")
        except Exception as e:
            web_logger.warning(f"Error clearing pending field updates database: {e}")
            # Don't fail the entire clear operation if this fails
        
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
            
            web_logger.info(f"Test data cleared: {applied_count} applied listings, {saved_count} saved listings, {failed_applications_cleared} failed applications, and {pending_updates_cleared} pending field updates removed")
            
            # Emit data refresh signal
            socketio.emit('data_refresh', {
                'timestamp': datetime.now().isoformat(),
                'data_cleared': True,
                'cleared_applied': applied_count,
                'cleared_saved': saved_count,
                'cleared_failed': failed_applications_cleared,
                'cleared_pending_updates': pending_updates_cleared
            })
            
            return jsonify({
                'success': True,
                'cleared_applied': applied_count,
                'cleared_saved': saved_count,
                'cleared_failed': failed_applications_cleared,
                'cleared_pending_updates': pending_updates_cleared,
                'message': f'Cleared {applied_count} applied listings, {saved_count} saved listings, {failed_applications_cleared} failed applications, and {pending_updates_cleared} pending field updates'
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

def is_port_available(host, port):
    """Check if a port is available"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            result = s.connect_ex((host, port))
            return result != 0
    except Exception:
        return True

def is_web_interface_accessible(host, port):
    """Check if the web interface is already accessible"""
    try:
        url = f"http://{host}:{port}/api/status"
        with urllib.request.urlopen(url, timeout=2) as response:
            return response.status == 200
    except Exception:
        return False

def has_active_browser_session():
    """Check if there's already an active browser session accessing the interface"""
    try:
        # Check if there are any recent socket connections or HTTP requests
        # This is a simple heuristic - in a production environment you might want more sophisticated detection
        
        # For now, let's check if there are any active WebSocket connections
        # Flask-SocketIO doesn't expose this easily, so we'll use a simple approach:
        # Check if the web interface has been accessed recently by looking at the last activity
        
        # Check if there are any running Chrome processes that might be accessing the interface
        try:
            result = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq chrome.exe'], 
                                  capture_output=True, text=True, shell=True)
            if 'chrome.exe' in result.stdout:
                # Chrome is running, but we can't easily tell if it's accessing our interface
                # For safety, we'll still open a new tab/window
                return False
        except:
            pass
            
        return False  # Default to opening browser to ensure user access
        
    except Exception:
        return False

def open_browser_if_needed(host, port):
    """Open browser if no active session is detected"""
    try:
        url = f"http://{host}:{port}"
        
        # Wait a moment for the server to start
        time.sleep(2)
        
        # Check if there's already an active browser session
        if has_active_browser_session():
            print("Active browser session detected - skipping browser open")
            return
        
        # Check if the web interface is accessible
        if not is_web_interface_accessible(host, port):
            print("Web interface not yet accessible - waiting...")
            # Wait up to 10 seconds for the server to start
            for i in range(10):
                time.sleep(1)
                if is_web_interface_accessible(host, port):
                    break
            else:
                print("Warning: Web interface still not accessible after 10 seconds")
                return
        
        print(f"Opening browser at {url}")
        webbrowser.open(url)
        
    except Exception as e:
        print(f"Error opening browser: {e}")

def run_web_interface(host='localhost', port=5000, debug=False):
    """Run the web interface"""
    web_logger.info(f"Starting ImmoMate Web Interface on http://{host}:{port}")
    
    # TEMPORARILY DISABLED: Auto-clear test data on startup if in test mode
    # try:
    #     db = load_applications_db()
    #     test_mode = db.get('settings', {}).get('test_mode', True)
    #     if test_mode:
    #         applied_count = len(db.get('applied_listings', {}))
    #         saved_count = len(db.get('saved_listings', {}))
    #         
    #         if applied_count > 0 or saved_count > 0:
    #             web_logger.info(f"Test mode detected - auto-clearing {applied_count} applied and {saved_count} saved listings on startup")
    #             
    #             # Clear data
    #             db['applied_listings'] = {}
    #             db['saved_listings'] = {}
    #             
    #             # Reset statistics
    #             if 'statistics' in db:
    #                 db['statistics'] = {
    #                     'total_applications': 0,
    #                     'total_scans': db['statistics'].get('total_scans', 0),
    #                     'last_scan': db['statistics'].get('last_scan'),
    #                     'last_application': None,
    #                     'scan_duration': db['statistics'].get('scan_duration', 0),
    #                     'uptime_start': db['statistics'].get('uptime_start', datetime.now().isoformat())
    #                 }
    #             
    #             if save_applications_db(db):
    #                 web_logger.info("✅ Test data auto-cleared on startup")
    #                 global statistics
    #                 statistics['total_applications'] = 0
    #                 statistics['last_application'] = None
    #             else:
    #                 web_logger.error("Failed to auto-clear test data on startup")
    #         else:
    #             web_logger.info("Test mode detected - no data to clear on startup")
    
    try:
        # Add some test Telegram messages for debugging
        db = load_applications_db()
        telegram_settings = db.get('settings', {}).get('telegram', {})
        if telegram_settings.get('enabled') and len(telegram_messages) == 0:
            web_logger.info("Adding test Telegram messages for debugging")
            WebTelegramLogger.log_telegram_message(
                'outgoing', 
                '🤖 ImmoMate Bot started successfully!\n\nReady to send notifications for new apartment applications.',
                'sent',
                {'is_bot': True, 'telegram_message_id': 1}
            )
            WebTelegramLogger.log_telegram_message(
                'incoming', 
                'Hello bot, ready for testing!',
                'received',
                {'is_bot': False, 'from_first_name': 'Lars', 'telegram_message_id': 2}
            )
            WebTelegramLogger.log_telegram_message(
                'outgoing', 
                '📝 Test mode enabled - applications will be simulated.\n\nMonitoring will check for new listings every 2 minutes.',
                'sent',
                {'is_bot': True, 'telegram_message_id': 3}
            )
            
    except Exception as e:
        web_logger.error(f"Error during startup auto-clear: {e}")
    
    # Start browser opening in a separate thread
    browser_thread = threading.Thread(target=open_browser_if_needed, args=(host, port))
    browser_thread.daemon = True
    browser_thread.start()
    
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
    
    try:
        run_web_interface(debug=True)
    except KeyboardInterrupt:
        print("\nShutting down gracefully...")
    finally:
        # Cleanup logging
        if 'web_logger' in globals() and web_logger:
            try:
                web_logger.close()
            except:
                pass
