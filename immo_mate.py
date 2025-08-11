from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.support.ui import Select
import time
import subprocess
import os
import sys
import json
import requests
from datetime import datetime
import logging
from logging_config import setup_logging, get_logger, log_performance, log_error_with_context, logged

# Initialize logging system
setup_logging(log_level=logging.INFO, log_to_file=True, log_to_console=True)

# Create specialized loggers
main_logger = get_logger('immomate.main')
scraping_logger = get_logger('scraping')
telegram_logger = get_logger('telegram')
perf_logger = get_logger('performance')
error_logger = get_logger('error')

# Global web logger instance
web_logger = None

def set_web_logger(logger):
    """Set the web logger instance"""
    global web_logger
    web_logger = logger
    main_logger.info("Web logger interface connected")

def log_to_web(level, message):
    """Log message to web interface if available"""
    if web_logger:
        web_logger.log(level, message)

def log_telegram_to_web(message_type, content, status='sent'):
    """Log Telegram message to web interface if available"""
    try:
        # First try to use the direct web interface approach
        from web_interface import WebTelegramLogger
        WebTelegramLogger.log_telegram_message(message_type, content, status, {'is_bot': True})
        main_logger.info(f"Logged Telegram {message_type} message to web interface: {content[:50]}...")
    except ImportError:
        # Web interface not available, skip silently
        pass
    except Exception as e:
        # If there's any other error, try a different approach
        try:
            import requests
            # Try to post to web interface API if it's running
            payload = {
                'type': message_type,
                'content': content,
                'status': status,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'is_bot': True
            }
            response = requests.post('http://localhost:5000/api/log_telegram', 
                                   json=payload, timeout=2)
            if response.status_code == 200:
                main_logger.info(f"Posted Telegram message to web API: {content[:50]}...")
        except:
            # If all fails, just continue silently
            pass

class ImmoScoutWebManipulator:
    def __init__(self, remote_debugging_port=9222):
        self.remote_debugging_port = remote_debugging_port
        self.chrome_profile_path = os.path.join(os.getcwd(), "chrome-profile")
        self.driver = None
        self.collected_listings = []  # Store all found listings
        self.config_file = os.path.join(os.getcwd(), "config.json")
        self.applications_db_file = os.path.join(os.getcwd(), "applications_db.json")
        self.downloads_dir = os.path.join(os.getcwd(), "downloaded_listings")
        self.config = self.load_config()
        self.applications_db = self.load_applications_db()
        
        # Create downloads directory if it doesn't exist
        os.makedirs(self.downloads_dir, exist_ok=True)
        
        # Ensure Chrome is running with remote debugging
        self.ensure_chrome_running()
        
        # Connect to Chrome
        chrome_options = Options()
        chrome_options.add_experimental_option("debuggerAddress", f"localhost:{remote_debugging_port}")
        self.driver = webdriver.Chrome(options=chrome_options)

    def ensure_chrome_running(self):
        """Ensure Chrome is running with remote debugging, start it if not"""
        print("Checking if Chrome is running with remote debugging...")
        
        # Check if port is already in use
        try:
            result = subprocess.run(['netstat', '-an'], capture_output=True, text=True, shell=True)
            if f":{self.remote_debugging_port}" in result.stdout:
                print(f"✅ Chrome appears to be running on port {self.remote_debugging_port}")
                return
        except:
            pass
        
        print(f"🚀 Starting Chrome with remote debugging on port {self.remote_debugging_port}...")
        
        # Try to find Chrome executable
        chrome_paths = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expanduser(r"~\AppData\Local\Google\Chrome\Application\chrome.exe")
        ]
        
        chrome_exe = None
        for path in chrome_paths:
            if os.path.exists(path):
                chrome_exe = path
                break
        
        if not chrome_exe:
            print("❌ Chrome executable not found. Please install Google Chrome or update the path.")
            sys.exit(1)
        
        # Create chrome profile directory if it doesn't exist
        os.makedirs(self.chrome_profile_path, exist_ok=True)
        
        # Start Chrome with remote debugging
        try:
            chrome_cmd = [
                chrome_exe,
                f"--remote-debugging-port={self.remote_debugging_port}",
                f"--user-data-dir={self.chrome_profile_path}",
                "--no-first-run",
                "--no-default-browser-check"
            ]
            
            print(f"Starting Chrome: {' '.join(chrome_cmd)}")
            subprocess.Popen(chrome_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            
            # Wait for Chrome to start
            print("⏳ Waiting for Chrome to start...")
            time.sleep(5)
            
            # Verify Chrome is running
            for i in range(10):  # Try for 10 seconds
                try:
                    result = subprocess.run(['netstat', '-an'], capture_output=True, text=True, shell=True)
                    if f":{self.remote_debugging_port}" in result.stdout:
                        print("✅ Chrome started successfully!")
                        return
                except:
                    pass
                time.sleep(1)
            
            print("⚠️ Chrome may not have started properly, but continuing...")
            
        except Exception as e:
            print(f"❌ Error starting Chrome: {e}")
            print("Please start Chrome manually with:")
            print(f'chrome.exe --remote-debugging-port={self.remote_debugging_port} --user-data-dir="{self.chrome_profile_path}"')
            sys.exit(1)

    def load_config(self):
        """Load configuration from config.json"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            else:
                print(f"⚠️ Config file not found at {self.config_file}")
                return {}
        except Exception as e:
            print(f"❌ Error loading config: {e}")
            return {}

    def load_applications_db(self):
        """Load applications database from applications_db.json"""
        try:
            if os.path.exists(self.applications_db_file):
                with open(self.applications_db_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            else:
                print(f"⚠️ Applications database not found at {self.applications_db_file}")
                return {"settings": {"test_mode": True}, "applied_listings": {}, "general_form_fields": {}}
        except Exception as e:
            print(f"❌ Error loading applications database: {e}")
            return {"settings": {"test_mode": True}, "applied_listings": {}, "general_form_fields": {}}

    def save_applications_db(self):
        """Save applications database to applications_db.json"""
        try:
            with open(self.applications_db_file, 'w', encoding='utf-8') as f:
                json.dump(self.applications_db, f, indent=2, ensure_ascii=False)
            print(f"✅ Applications database saved to {self.applications_db_file}")
        except Exception as e:
            print(f"❌ Error saving applications database: {e}")

    def save_failed_application(self, obid, failure_reason, error_message="", listing_details=None):
        """Save a failed application to the failed applications database"""
        try:
            failed_db_file = "failed_applications_db.json"
            
            # Load existing failed applications
            try:
                if os.path.exists(failed_db_file):
                    with open(failed_db_file, 'r', encoding='utf-8') as f:
                        failed_db = json.load(f)
                else:
                    failed_db = {'applications': {}}
            except:
                failed_db = {'applications': {}}
            
            # Add new failed application
            failed_db['applications'][obid] = {
                'failed_date': datetime.now().isoformat(),
                'failure_reason': failure_reason,
                'error_message': error_message,
                'listing_details': listing_details or {}
            }
            failed_db['last_updated'] = datetime.now().isoformat()
            
            # Save to file
            with open(failed_db_file, 'w', encoding='utf-8') as f:
                json.dump(failed_db, f, indent=2, ensure_ascii=False)
            
            print(f"❌ Failed application saved for listing {obid}: {failure_reason}")
            
            # Send Telegram notification about the failure
            if listing_details:
                title = listing_details.get('title', 'Unknown listing')
                price = listing_details.get('price', 'N/A')
                address = listing_details.get('address', 'N/A')
                
                telegram_message = f"🚫 APPLICATION FAILED!\n\n📍 {title}\n💰 {price}\n📍 {address}\n\n❌ Reason: {failure_reason}\n📝 Error: {error_message}"
                self.send_telegram_message(telegram_message)
            
            return True
            
        except Exception as e:
            print(f"❌ Error saving failed application: {e}")
            return False

    def send_telegram_message(self, message):
        """Send a message via Telegram bot"""
        try:
            telegram_settings = self.applications_db.get("settings", {}).get("telegram", {})
            
            if not telegram_settings.get("enabled", False):
                return False
            
            bot_token = telegram_settings.get("bot_token", "")
            chat_id = telegram_settings.get("chat_id", "")
            
            if not bot_token or not chat_id:
                print("⚠️ Telegram bot_token or chat_id not configured")
                return False
            
            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            
            # Format message for Telegram (escape special characters for MarkdownV2)
            # For simplicity, we'll use plain text mode
            payload = {
                "chat_id": chat_id,
                "text": message
            }
            
            response = requests.post(url, json=payload, timeout=10)
            
            if response.status_code == 200:
                print("✅ Telegram notification sent")
                result = response.json().get('result', {})
                # Log to web interface with more details
                log_telegram_to_web('outgoing', message, 'sent')
                log_to_web('INFO', f"Telegram message sent: {message[:100]}...")
                return True
            else:
                print(f"❌ Telegram send failed: {response.status_code} - {response.text}")
                # Log to web interface
                log_telegram_to_web('outgoing', message, 'failed')
                log_to_web('ERROR', f"Telegram send failed: {response.status_code}")
                return False
                log_to_web('ERROR', f"Telegram send failed: {response.status_code}")
                return False
                
        except Exception as e:
            print(f"❌ Error sending Telegram message: {e}")
            # Log to web interface
            log_to_web('ERROR', f"Error sending Telegram message: {e}")
            return False

    def notify_missing_fields(self, obid, missing_fields, listing_title="Unknown"):
        """Send Telegram notification about missing fields"""
        try:
            telegram_settings = self.applications_db.get("settings", {}).get("telegram", {})
            
            if not telegram_settings.get("notify_missing_fields", True):
                return
            
            message = f"🔧 MISSING FIELDS DETECTED\n\n"
            message += f"📋 Listing: {obid}\n"
            message += f"🏠 Title: {listing_title[:50]}...\n\n"
            message += f"Missing {len(missing_fields)} field(s):\n"
            
            for field in missing_fields[:10]:  # Limit to 10 fields to avoid long messages
                field_name = field.get('name', 'Unknown')
                field_label = field.get('label', 'Unknown')
                field_type = field.get('type', 'Unknown')
                required = field.get('required', False)
                req_text = " ⚠️ REQUIRED" if required else ""
                
                message += f"• {field_name} ({field_type}): {field_label}{req_text}\n"
            
            if len(missing_fields) > 10:
                message += f"... and {len(missing_fields) - 10} more fields\n"
            
            message += f"\n📝 Please add these fields to your applications_db.json file"
            message += f"\n🌐 View listing: https://www.immobilienscout24.de/expose/{obid}"
            
            self.send_telegram_message(message)
            
        except Exception as e:
            print(f"Error sending missing fields notification: {e}")

    def notify_new_application(self, obid, listing_title="Unknown", success=True, test_mode=True):
        """Send Telegram notification about new application with detailed information"""
        try:
            telegram_settings = self.applications_db.get("settings", {}).get("telegram", {})
            
            if not telegram_settings.get("notify_new_applications", True):
                return
            
            # Get application data from database
            application_data = self.applications_db.get("applied_listings", {}).get(obid, {})
            application_fields = application_data.get("application_data", {})
            listing_details = application_data.get("listing_details", {})
            general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
            
            # Build basic message
            if success:
                status_emoji = "🧪" if test_mode else "✅"
                status_text = "TEST MODE" if test_mode else "APPLIED"
                message = f"{status_emoji} NEW APPLICATION {status_text}!\n\n"
            else:
                message = f"❌ APPLICATION FAILED\n\n"
            
            # Listing Information
            message += f"🏠 {listing_details.get('title', listing_title)}\n"
            message += f"� {listing_details.get('price', 'N/A')}\n"
            message += f"📐 {listing_details.get('rooms', 'N/A')} • {listing_details.get('sqm', 'N/A')}\n"
            message += f"📍 {listing_details.get('address', 'N/A')}\n\n"
            
            # Application Message (if available)
            message_text = general_fields.get('message', {}).get('value', '')
            if not message_text:
                # Check if message was filled in this specific application
                for text_area in application_fields.get('text_areas', []):
                    if text_area.get('name') == 'message' and text_area.get('value'):
                        message_text = text_area.get('value')
                        break
            
            if message_text and message_text.strip():
                message += f"📝 APPLICATION MESSAGE:\n{message_text[:200]}...\n\n" if len(message_text) > 200 else f"📝 APPLICATION MESSAGE:\n{message_text}\n\n"
            
            # Key Personal Information
            personal_info = []
            
            # Process input fields
            for field in application_fields.get('fields', []):
                field_name = field.get('name', '')
                field_value = field.get('value', '')
                if field_value and field_value.strip():
                    if field_name in ['firstName', 'lastName']:
                        personal_info.append(f"👤 {field.get('label', field_name)}: {field_value}")
                    elif field_name in ['emailAddress']:
                        personal_info.append(f"📧 Email: {field_value}")
                    elif field_name in ['phoneNumber']:
                        personal_info.append(f"📱 Phone: {field_value}")
                    elif field_name in ['city', 'postcode']:
                        personal_info.append(f"📍 {field.get('label', field_name)}: {field_value}")
                    elif field_name in ['incomeAmount']:
                        personal_info.append(f"💰 Income: {field_value} €")
                    elif field_name in ['numberOfAdults', 'numberOfKids']:
                        personal_info.append(f"👥 {field.get('label', field_name)}: {field_value}")
            
            # Process dropdowns (important selections)
            for field in application_fields.get('dropdowns', []):
                selected_option = next((opt for opt in field.get('options', []) if opt.get('selected')), None)
                if selected_option and selected_option.get('text'):
                    field_name = field.get('name', '')
                    selected_text = selected_option.get('text')
                    if field_name in ['salutation']:
                        personal_info.append(f"🎯 Salutation: {selected_text}")
                    elif field_name in ['employmentRelationship']:
                        personal_info.append(f"💼 Employment: {selected_text}")
                    elif field_name in ['income']:
                        personal_info.append(f"💰 Income Range: {selected_text}")
                    elif field_name in ['moveInDateType']:
                        personal_info.append(f"📅 Move-in: {selected_text}")
                    elif field_name in ['hasPets']:
                        personal_info.append(f"🐕 Pets: {selected_text}")
            
            # Add personal information if available
            if personal_info:
                message += f"👤 PERSONAL INFO:\n"
                for info in personal_info[:8]:  # Limit to first 8 items to avoid too long messages
                    message += f"• {info}\n"
                if len(personal_info) > 8:
                    message += f"• ... and {len(personal_info) - 8} more details\n"
                message += "\n"
            
            # Important checkboxes/agreements
            agreements = []
            for field in application_fields.get('checkboxes', []):
                if field.get('checked'):
                    field_name = field.get('name', '')
                    field_label = field.get('label', field_name)
                    if 'profile' in field_name.lower() or 'privacy' in field_name.lower():
                        agreements.append(f"✅ Profile sharing: Yes")
                    elif 'newsletter' in field_name.lower():
                        agreements.append(f"✅ Newsletter: Yes")
                    elif 'relocation' in field_name.lower():
                        agreements.append(f"✅ Relocation offers: Yes")
            
            if agreements:
                message += f"📋 AGREEMENTS:\n"
                for agreement in agreements:
                    message += f"• {agreement}\n"
                message += "\n"
            
            # Technical Details
            message += f"🔧 TECHNICAL INFO:\n"
            message += f"• ID: {obid}\n"
            message += f"• Mode: {'Test (not submitted)' if test_mode else 'Live (submitted)'}\n"
            message += f"• Time: {datetime.now().strftime('%H:%M:%S')}\n"
            message += f"• Fields filled: {len(application_fields.get('fields', []))}\n"
            
            # Add link to listing
            message += f"\n🌐 View listing: https://www.immobilienscout24.de/expose/{obid}"
            
            self.send_telegram_message(message)
            
        except Exception as e:
            print(f"Error sending detailed application notification: {e}")
            # Fallback to simple notification
            try:
                fallback_message = f"{'🧪' if test_mode else '✅'} NEW APPLICATION {'TEST' if test_mode else 'SUBMITTED'}!\n\n📋 ID: {obid}\n🏠 {listing_title}\n⏰ {datetime.now().strftime('%H:%M:%S')}"
                self.send_telegram_message(fallback_message)
            except:
                print(f"Failed to send even fallback notification for {obid}")

    def notify_error(self, error_message, context="General"):
        """Send Telegram notification about errors"""
        try:
            telegram_settings = self.applications_db.get("settings", {}).get("telegram", {})
            
            if not telegram_settings.get("notify_errors", True):
                return
            
            message = f"🚨 ERROR NOTIFICATION\n\n"
            message += f"📍 Context: {context}\n"
            message += f"❌ Error: {str(error_message)[:200]}...\n"
            message += f"⏰ Time: {datetime.now().strftime('%H:%M:%S')}"
            
            self.send_telegram_message(message)
            
        except Exception as e:
            print(f"Error sending error notification: {e}")

    def setup_telegram_bot(self):
        """Interactive setup for Telegram bot"""
        print("\n🤖 TELEGRAM BOT SETUP")
        print("=" * 50)
        print("To get notifications, you need:")
        print("1. Create a bot with @BotFather on Telegram")
        print("2. Get your chat ID")
        print("=" * 50)
        
        print("\n📋 Step 1: Create a Telegram Bot")
        print("1. Open Telegram and search for @BotFather")
        print("2. Send /newbot command")
        print("3. Follow instructions to create your bot")
        print("4. Copy the bot token")
        
        bot_token = input("\n🔑 Enter your bot token: ").strip()
        
        print("\n📋 Step 2: Get your Chat ID")
        print("1. Send a message to your bot")
        print("2. Visit: https://api.telegram.org/bot{}/getUpdates".format(bot_token))
        print("3. Look for your chat ID in the response")
        
        chat_id = input("\n🆔 Enter your chat ID: ").strip()
        
        # Test the connection
        test_message = f"🎉 ImmoMate Telegram Bot Setup Complete!\n\nYou will now receive notifications for:\n• Missing application fields\n• New listings and applications\n• System errors"
        
        # Temporarily set the values to test
        if "telegram" not in self.applications_db["settings"]:
            self.applications_db["settings"]["telegram"] = {}
        
        self.applications_db["settings"]["telegram"]["bot_token"] = bot_token
        self.applications_db["settings"]["telegram"]["chat_id"] = chat_id
        self.applications_db["settings"]["telegram"]["enabled"] = True
        
        print("\n🧪 Testing connection...")
        if self.send_telegram_message(test_message):
            print("✅ Telegram bot setup successful!")
            self.save_applications_db()
            return True
        else:
            print("❌ Telegram bot setup failed!")
            print("Please check your bot token and chat ID")
            return False

    def download_listing_page(self, obid):
        """Download the listing page for archival purposes"""
        try:
            detail_url = f"https://www.immobilienscout24.de/expose/{obid}"
            
            # Create filename with timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"listing_{obid}_{timestamp}.html"
            filepath = os.path.join(self.downloads_dir, filename)
            
            # Get page source
            current_url = self.driver.current_url
            self.driver.get(detail_url)
            time.sleep(2)
            
            page_source = self.driver.page_source
            
            # Save to file
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(page_source)
            
            print(f"📁 Downloaded listing page: {filename}")
            
            # Return to previous page
            self.driver.get(current_url)
            time.sleep(1)
            
            return filepath
            
        except Exception as e:
            print(f"❌ Error downloading listing page for {obid}: {e}")
            return None

    def is_already_applied(self, obid):
        """Check if we already applied to this listing"""
        return obid in self.applications_db.get("applied_listings", {})

    def mark_as_applied(self, obid, application_data, listing_data=None):
        """Mark a listing as applied to"""
        if "applied_listings" not in self.applications_db:
            self.applications_db["applied_listings"] = {}
        
        application_record = {
            "applied_date": datetime.now().isoformat(),
            "test_mode": self.applications_db.get("settings", {}).get("test_mode", True),
            "application_data": application_data
        }
        
        # Add listing details if provided
        if listing_data:
            application_record["listing_details"] = {
                "title": listing_data.get("title", "N/A"),
                "price": listing_data.get("price", "N/A"),
                "rooms": listing_data.get("rooms", "N/A"), 
                "sqm": listing_data.get("sqm", "N/A"),
                "contact_name": listing_data.get("contact_name", "N/A"),
                "address": listing_data.get("address", "N/A"),
                "saved_search": listing_data.get("saved_search", "N/A")
            }
        
        self.applications_db["applied_listings"][obid] = application_record
        self.save_applications_db()

    def get_field_value(self, field_name, field_type="input"):
        """Get value for a field from general form fields database"""
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        if field_name in general_fields:
            field_config = general_fields[field_name]
            if field_type == "select":
                return field_config.get("value")
            elif field_type == "checkbox":
                return field_config.get("checked", False)
            else:
                return field_config.get("value", "")
        
        return None

    def check_missing_fields(self, discovered_fields):
        """Check if any discovered fields are missing from our general database"""
        missing_fields = []
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        # Check ALL input fields (both required and optional)
        for field in discovered_fields.get("fields", []):
            field_name = field.get("name")
            if field_name and field_name not in general_fields:
                missing_fields.append({
                    "name": field_name,
                    "type": "input",
                    "label": field.get("label", "Unknown"),
                    "required": field.get("required", False),
                    "placeholder": field.get("placeholder", "")
                })
        
        # Check ALL dropdowns (both required and optional)
        for field in discovered_fields.get("dropdowns", []):
            field_name = field.get("name")
            if field_name and field_name not in general_fields:
                missing_fields.append({
                    "name": field_name,
                    "type": "select",
                    "label": field.get("label", "Unknown"),
                    "options": [opt.get("value", "") for opt in field.get("options", [])],
                    "required": field.get("required", False)
                })
        
        # Check ALL text areas (both required and optional)
        for field in discovered_fields.get("text_areas", []):
            field_name = field.get("name")
            if field_name and field_name not in general_fields and field_name != "g-recaptcha-response":
                missing_fields.append({
                    "name": field_name,
                    "type": "textarea",
                    "label": field.get("label", "Unknown"),
                    "required": field.get("required", False)
                })
        
        # Check ALL checkboxes (both required and optional) 
        for field in discovered_fields.get("checkboxes", []):
            field_name = field.get("name")
            if field_name and field_name not in general_fields:
                missing_fields.append({
                    "name": field_name,
                    "type": "checkbox",
                    "label": field.get("label", "Unknown"),
                    "required": field.get("required", False),
                    "value": field.get("value", "")
                })
        
        return missing_fields

    def ask_user_for_missing_fields(self, missing_fields):
        """Ask user if they want to proceed despite missing fields (or auto-proceed in auto mode)"""
        auto_apply = self.applications_db.get("settings", {}).get("auto_apply", False)
        fast_mode = self.applications_db.get("settings", {}).get("fast_mode", False)
        
        if auto_apply:
            if fast_mode:
                print(f"⚡ AUTO: Proceeding with {len(missing_fields)} missing fields")
            else:
                print(f"\n🤖 AUTO-APPLY MODE: Proceeding despite {len(missing_fields)} missing fields")
                for field in missing_fields:
                    field_name = field['name']
                    field_label = field.get('label', 'Unknown')
                    required = field.get('required', False)
                    req_text = " (REQUIRED)" if required else ""
                    print(f"   - {field_name}{req_text}: {field_label}")
                print("Add these to applications_db.json for complete automation.")
            return True
        
        print(f"\n⚠️ MISSING FIELD INFORMATION")
        print("=" * 50)
        print("The following fields are required but not in your database:")
        
        for field in missing_fields:
            field_type = field['type']
            field_name = field['name']
            field_label = field.get('label', 'Unknown')
            required = field.get('required', False)
            req_text = " (REQUIRED)" if required else ""
            
            if field_type == "select" and 'options' in field:
                options_text = ", ".join(field['options'][:5])  # Show first 5 options
                if len(field['options']) > 5:
                    options_text += "..."
                print(f"   - {field_name}{req_text}: {field_label} [Options: {options_text}]")
            else:
                print(f"   - {field_name}{req_text}: {field_label}")
        
        print("\nYou can add these fields to your applications_db.json file later.")
        
        while True:
            choice = input("\n👤 Proceed with application anyway? (y/n): ").strip().lower()
            if choice in ['y', 'yes']:
                return True
            elif choice in ['n', 'no']:
                return False
            else:
                print("Please enter 'y' or 'n'")

    def add_missing_field_to_database(self, field_info):
        """Automatically add a missing field to the general database with suggested value"""
        try:
            general_fields = self.applications_db.setdefault("general_form_fields", {}).setdefault("common_fields", {})
            
            field_name = field_info["name"]
            field_type = field_info["type"]
            field_label = field_info.get("label", "Unknown")
            
            # Get suggested value based on field type and name
            suggested_value = self.get_suggested_field_value(field_info)
            
            # Create field entry
            field_entry = {
                "value": suggested_value,
                "label": field_label,
                "type": field_type,
                "auto_added": True,
                "added_date": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            }
            
            # Add additional field-specific information
            if field_type == "select" and "options" in field_info:
                field_entry["options"] = field_info["options"]
            if field_info.get("required", False):
                field_entry["required"] = True
            if field_info.get("placeholder"):
                field_entry["placeholder"] = field_info["placeholder"]
                
            general_fields[field_name] = field_entry
            
            print(f"✅ Auto-added field '{field_name}' with suggested value: '{suggested_value}'")
            return True
            
        except Exception as e:
            print(f"❌ Error adding field to database: {e}")
            return False

    def suggest_field_values(self, field_info):
        """Suggest intelligent default values for different field types and names"""
        field_name = field_info["name"].lower()
        field_type = field_info["type"]
        field_label = field_info.get("label", "").lower()
        
        # Get user's existing data for reference
        user_data = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        # Common field name patterns and their suggested values
        name_suggestions = {
            # Personal Information
            "vorname": user_data.get("first_name", {}).get("value", ""),
            "nachname": user_data.get("last_name", {}).get("value", ""),
            "first_name": user_data.get("first_name", {}).get("value", ""),
            "last_name": user_data.get("last_name", {}).get("value", ""),
            "name": user_data.get("first_name", {}).get("value", "") + " " + user_data.get("last_name", {}).get("value", ""),
            "email": user_data.get("email", {}).get("value", ""),
            "telefon": user_data.get("phone", {}).get("value", ""),
            "phone": user_data.get("phone", {}).get("value", ""),
            "handy": user_data.get("phone", {}).get("value", ""),
            "mobile": user_data.get("phone", {}).get("value", ""),
            
            # Address Information
            "strasse": user_data.get("street", {}).get("value", ""),
            "street": user_data.get("street", {}).get("value", ""),
            "hausnummer": user_data.get("house_number", {}).get("value", ""),
            "plz": user_data.get("zip_code", {}).get("value", ""),
            "postleitzahl": user_data.get("zip_code", {}).get("value", ""),
            "zip": user_data.get("zip_code", {}).get("value", ""),
            "ort": user_data.get("city", {}).get("value", ""),
            "stadt": user_data.get("city", {}).get("value", ""),
            "city": user_data.get("city", {}).get("value", ""),
            
            # Financial Information  
            "einkommen": user_data.get("income", {}).get("value", ""),
            "income": user_data.get("income", {}).get("value", ""),
            "gehalt": user_data.get("income", {}).get("value", ""),
            "salary": user_data.get("income", {}).get("value", ""),
            "beruf": user_data.get("occupation", {}).get("value", ""),
            "occupation": user_data.get("occupation", {}).get("value", ""),
            "job": user_data.get("occupation", {}).get("value", ""),
            
            # Rental specific
            "miete": "Ja",
            "rent": "Yes", 
            "einzug": "",
            "move_in": "",
            "movein": "",
            "bezug": "",
            "verfügbar": "",
            "available": "",
            
            # Common dropdowns
            "anrede": "Herr",
            "title": "Mr",
            "geschlecht": "männlich",
            "gender": "male",
            "familienstand": "ledig",
            "marital_status": "single",
            "haustiere": "Nein",
            "pets": "No",
            "raucher": "Nein", 
            "smoker": "No",
            "kinder": "Nein",
            "children": "No"
        }
        
        # Check for exact matches first
        for pattern, value in name_suggestions.items():
            if pattern in field_name and value:
                return value
                
        # Check label for additional context
        for pattern, value in name_suggestions.items():
            if pattern in field_label and value:
                return value
        
        # Type-based defaults
        if field_type == "checkbox":
            # Most checkboxes for terms/privacy should be checked
            if any(term in field_name for term in ["terms", "privacy", "agb", "datenschutz", "agree", "accept"]):
                return "true"
            return "false"
        elif field_type == "select":
            # Return first option for dropdowns if available
            options = field_info.get("options", [])
            if options:
                return options[0]
        elif field_type == "textarea":
            # Message fields get a polite message
            if any(term in field_name for term in ["message", "nachricht", "comment", "bemerkung", "text"]):
                return "Guten Tag,\n\nvielen Dank für Ihr Angebot. Ich interessiere mich sehr für die Wohnung und würde gerne einen Besichtigungstermin vereinbaren.\n\nMit freundlichen Grüßen"
            return ""
        
        return ""

    def get_suggested_field_value(self, field_info):
        """Get the best suggested value for a field"""
        suggestion = self.suggest_field_values(field_info)
        
        # If we have a good suggestion, use it
        if suggestion and suggestion.strip():
            return suggestion
            
        # Otherwise provide type-appropriate defaults
        field_type = field_info["type"]
        if field_type == "checkbox":
            return "false"
        elif field_type == "select":
            options = field_info.get("options", [])
            return options[0] if options else ""
        else:
            return ""

    def fill_and_submit_application(self, obid, discovered_fields, listing_data=None):
        """Fill out the application form and submit (or simulate in test mode)"""
        print("="*80)
        print(f"PREMIUM DEBUG: STARTING fill_and_submit_application for listing {obid}")
        print(f"PREMIUM DEBUG: Number of checkboxes discovered: {len(discovered_fields.get('checkboxes', []))}")
        print("="*80)
        
        # Debug: Print all checkbox details
        for i, field in enumerate(discovered_fields.get("checkboxes", [])):
            field_name = field.get("name", "")
            field_label = field.get("label", "")
            print(f"PREMIUM DEBUG: Checkbox {i}: name='{field_name}', label='{repr(field_label)}'")
        
        try:
            test_mode = self.applications_db.get("settings", {}).get("test_mode", True)
            fast_mode = self.applications_db.get("settings", {}).get("fast_mode", False)
            
            # Check for premium package requirements before filling any fields
            premium_required = False
            premium_details = ""
            
            print(f"PREMIUM DEBUG: Checking {len(discovered_fields.get('checkboxes', []))} checkboxes for premium indicators")
            
            for field in discovered_fields.get("checkboxes", []):
                if field.get("name") == "selectedArticle":
                    label = field.get("label", "")
                    print(f"PREMIUM DEBUG: Found selectedArticle with label: {repr(label)}")
                    
                    # Check for premium indicators (including the encoded euro symbol)
                    premium_indicators = ["€", "â‚¬", "Beliebt", "Premium", "Monate", "Mindestlaufzeit", "/", "Monat"]
                    found_indicators = [indicator for indicator in premium_indicators if indicator in label]
                    
                    if found_indicators:
                        premium_required = True
                        premium_details = label.replace('\n', ' - ')
                        print(f"PREMIUM DEBUG: PREMIUM DETECTED! Found indicators: {found_indicators}")
                        print(f"PREMIUM DEBUG: Premium details: {premium_details}")
                        break
                    else:
                        print(f"PREMIUM DEBUG: No premium indicators found in label")
            
            print(f"PREMIUM DEBUG: Premium required result: {premium_required}")
            print("="*80)
            
            if premium_required:
                # Save as failed application due to premium requirement
                print(f"PREMIUM DEBUG: Saving failed application for {obid}")
                self.save_failed_application(
                    obid, 
                    f"Premium package required: {premium_details}", 
                    f"This listing requires a premium subscription: {premium_details}",
                    listing_data
                )
                print(f"PREMIUM FAILURE: Application failed for listing {obid} - Premium package required")
                return False
            
            print(f"📝 Filling application form for listing {obid}...")
            
            # Reduce delays in fast mode
            field_delay = 0.1 if fast_mode else 0.5
            
            # Fill input fields
            for field in discovered_fields.get("fields", []):
                field_name = field.get("name")
                if field_name:
                    value = self.get_field_value(field_name, "input")
                    if value:
                        try:
                            element = self.driver.find_element(By.NAME, field_name)
                            element.clear()
                            element.send_keys(str(value))
                            if fast_mode:
                                print(f"   ✅ {field_name}: {value}")
                            else:
                                print(f"   ✅ Filled {field_name}: {value}")
                        except:
                            try:
                                element = self.driver.find_element(By.ID, field.get("id", ""))
                                element.clear()
                                element.send_keys(str(value))
                                if fast_mode:
                                    print(f"   ✅ {field_name} (ID): {value}")
                                else:
                                    print(f"   ✅ Filled {field_name} by ID: {value}")
                            except:
                                if not fast_mode:
                                    print(f"   ⚠️ Could not fill {field_name}")
                        
                        if not fast_mode:
                            time.sleep(field_delay)
            
            # Fill dropdowns
            for field in discovered_fields.get("dropdowns", []):
                field_name = field.get("name")
                if field_name:
                    value = self.get_field_value(field_name, "select")
                    if value:
                        try:
                            select_element = self.driver.find_element(By.NAME, field_name)
                            select = Select(select_element)
                            select.select_by_value(value)
                            if fast_mode:
                                print(f"   ✅ {field_name}: {value}")
                            else:
                                print(f"   ✅ Selected {field_name}: {value}")
                        except:
                            if not fast_mode:
                                print(f"   ⚠️ Could not select {field_name}")
                        
                        if not fast_mode:
                            time.sleep(field_delay)
            
            # Fill text areas (message)
            for field in discovered_fields.get("text_areas", []):
                field_name = field.get("name")
                if field_name == "message":
                    value = self.get_field_value(field_name, "textarea")
                    if value:
                        try:
                            element = self.driver.find_element(By.NAME, field_name)
                            element.clear()
                            element.send_keys(value)
                            print(f"   ✅ Message filled")
                        except:
                            try:
                                element = self.driver.find_element(By.ID, field.get("id", ""))
                                element.clear()
                                element.send_keys(value)
                                print(f"   ✅ Message filled (ID)")
                            except:
                                if not fast_mode:
                                    print(f"   ⚠️ Could not fill message field")
            
            # Handle checkboxes
            for field in discovered_fields.get("checkboxes", []):
                field_name = field.get("name")
                if field_name:
                    should_check = self.get_field_value(field_name, "checkbox")
                    if should_check is not None:
                        try:
                            element = self.driver.find_element(By.NAME, field_name)
                            if should_check and not element.is_selected():
                                element.click()
                                print(f"   ✅ Checked {field_name}")
                            elif not should_check and element.is_selected():
                                element.click()
                                print(f"   ✅ Unchecked {field_name}")
                        except:
                            print(f"   ⚠️ Could not handle checkbox {field_name}")
            
            if test_mode:
                print(f"🧪 TEST MODE: Application filled but NOT submitted for listing {obid}")
                print("   In production mode, this would submit the application.")
                return True
            else:
                # In production mode, actually submit
                try:
                    submit_button = self.driver.find_element(By.XPATH, "//button[@type='submit' or contains(text(), 'Senden') or contains(text(), 'Abschicken')]")
                    submit_button.click()
                    print(f"✅ PRODUCTION MODE: Application submitted for listing {obid}")
                    # Reduced delay in fast mode
                    submit_delay = 1 if fast_mode else 2
                    time.sleep(submit_delay)
                    return True
                except:
                    print(f"❌ Could not find submit button for listing {obid}")
                    return False
                    
        except Exception as e:
            print(f"❌ Error filling application form for listing {obid}: {e}")
            return False

    def discover_application_fields(self, obid):
        """Open application dialog and discover required fields"""
        try:
            fast_mode = self.applications_db.get("settings", {}).get("fast_mode", False)
            
            # Navigate to listing detail page
            detail_url = f"https://www.immobilienscout24.de/expose/{obid}"
            if fast_mode:
                print(f"⚡ Opening dialog for {obid}...")
            else:
                print(f"🔍 Opening application dialog for listing {obid}...")
            
            # Store current URL
            current_url = self.driver.current_url
            
            # Visit listing page with optimized wait time
            self.driver.get(detail_url)
            wait_time = 2 if fast_mode else 4
            time.sleep(wait_time)
            
            # Look for "Nachricht" button with extensive selectors
            message_button = None
            message_selectors = [
                "//button[contains(text(), 'Nachricht')]",
                "//a[contains(text(), 'Nachricht')]",
                "//button[contains(text(), 'Kontakt')]",
                "//a[contains(text(), 'Kontakt')]",
                "//button[contains(text(), 'Bewerben')]",
                "//a[contains(text(), 'Bewerben')]",
                "//button[contains(text(), 'Anfrage')]",
                "//a[contains(text(), 'Anfrage')]",
                "//button[contains(@class, 'message')]",
                "//button[contains(@class, 'contact')]",
                "//button[contains(@data-qa, 'message')]",
                "//button[contains(@data-qa, 'contact')]",
                "//*[contains(text(), 'Nachricht schreiben')]",
                "//*[contains(text(), 'Kontakt aufnehmen')]",
                "//*[contains(text(), 'Jetzt bewerben')]",
                "//*[contains(text(), 'Anfrage stellen')]",
                "//button[contains(@id, 'contact')]",
                "//button[contains(@id, 'message')]"
            ]
            
            # Debug: Check what buttons are available on the page
            all_buttons = self.driver.find_elements(By.TAG_NAME, "button")
            all_links = self.driver.find_elements(By.TAG_NAME, "a")
            
            print(f"🔍 Found {len(all_buttons)} buttons and {len(all_links)} links on page")
            
            # Print some button texts for debugging
            button_texts = []
            for btn in all_buttons[:10]:  # First 10 buttons
                try:
                    text = btn.text.strip()
                    if text:
                        button_texts.append(text)
                except:
                    pass
            
            if button_texts:
                print(f"📋 Sample button texts: {', '.join(button_texts[:5])}")
            
            # Try each selector
            for i, selector in enumerate(message_selectors):
                try:
                    buttons = self.driver.find_elements(By.XPATH, selector)
                    for button in buttons:
                        if button.is_displayed() and button.is_enabled():
                            message_button = button
                            print(f"✅ Found message button using selector {i+1}: '{button.text.strip()}'")
                            break
                    if message_button:
                        break
                except Exception as e:
                    continue
            
            if not message_button:
                print(f"❌ No message/contact button found for listing {obid}")
                print(f"🔍 Available button texts: {', '.join(button_texts)}")
                
                # Check if this might be a contact form page already
                form_elements = self.driver.find_elements(By.TAG_NAME, "form")
                input_elements = self.driver.find_elements(By.TAG_NAME, "input")
                
                if form_elements or len(input_elements) > 3:
                    print(f"📋 Found form elements on page, analyzing directly...")
                    discovered_fields = self.analyze_form_fields(obid)
                    
                    # Return to previous page
                    self.driver.get(current_url)
                    time.sleep(2)
                    
                    return discovered_fields
                
                # Return to previous page
                self.driver.get(current_url)
                time.sleep(2)
                return None
            
            # Click the message button
            print(f"📝 Clicking button: '{message_button.text.strip()}'")
            try:
                # Try normal click first
                message_button.click()
            except:
                # If normal click fails, try JavaScript click
                self.driver.execute_script("arguments[0].click();", message_button)
            
            time.sleep(4)
            
            # Check if a new page loaded or if a modal appeared
            current_page_url = self.driver.current_url
            if current_page_url != detail_url:
                print(f"📄 Navigated to new page: {current_page_url}")
            else:
                print(f"📱 Modal or form appeared on same page")
            
            # Discover form fields
            discovered_fields = self.analyze_form_fields(obid)
            
            # Close dialog if possible (if we're still on the same page)
            if self.driver.current_url == detail_url:
                try:
                    close_selectors = [
                        "//button[contains(@class, 'close')]",
                        "//button[contains(text(), 'Schließen')]",
                        "//button[contains(text(), 'Abbrechen')]",
                        "//*[@aria-label='Close' or @aria-label='Schließen']",
                        "//button[contains(@class, 'modal-close')]",
                        "//*[contains(@class, 'close-button')]"
                    ]
                    for selector in close_selectors:
                        try:
                            close_button = self.driver.find_element(By.XPATH, selector)
                            if close_button.is_displayed():
                                close_button.click()
                                print("✅ Closed dialog")
                                break
                        except:
                            continue
                    else:
                        # If we can't close the dialog, press ESC
                        try:
                            self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
                            print("⌨️ Pressed ESC to close dialog")
                        except:
                            pass
                except:
                    pass
                
                time.sleep(2)
            
            # Return to previous page
            self.driver.get(current_url)
            time.sleep(2)
            
            return discovered_fields
            
        except Exception as e:
            print(f"❌ Error discovering fields for listing {obid}: {e}")
            # Try to return to previous page
            try:
                self.driver.get(current_url)
                time.sleep(2)
            except:
                pass
            return None

    def analyze_form_fields(self, obid):
        """Analyze the form fields in the application dialog"""
        discovered = {
            'listing_id': obid,
            'fields': [],
            'text_areas': [],
            'dropdowns': [],
            'checkboxes': [],
            'pre_filled': {}
        }
        
        try:
            # Wait for dialog to load
            time.sleep(2)
            
            # Find all input fields
            inputs = self.driver.find_elements(By.XPATH, "//input[@type='text' or @type='email' or @type='tel' or @type='date' or not(@type)]")
            for input_field in inputs:
                try:
                    field_info = {
                        'tag': 'input',
                        'type': input_field.get_attribute('type') or 'text',
                        'name': input_field.get_attribute('name'),
                        'id': input_field.get_attribute('id'),
                        'placeholder': input_field.get_attribute('placeholder'),
                        'value': input_field.get_attribute('value'),
                        'required': input_field.get_attribute('required') is not None,
                        'label': self.find_field_label(input_field)
                    }
                    
                    if field_info['value']:
                        discovered['pre_filled'][field_info['name'] or field_info['id']] = field_info['value']
                    
                    discovered['fields'].append(field_info)
                    
                except Exception as e:
                    print(f"Error analyzing input field: {e}")
            
            # Find text areas
            textareas = self.driver.find_elements(By.TAG_NAME, "textarea")
            for textarea in textareas:
                try:
                    field_info = {
                        'tag': 'textarea',
                        'name': textarea.get_attribute('name'),
                        'id': textarea.get_attribute('id'),
                        'placeholder': textarea.get_attribute('placeholder'),
                        'value': textarea.get_attribute('value') or textarea.text,
                        'required': textarea.get_attribute('required') is not None,
                        'label': self.find_field_label(textarea)
                    }
                    
                    if field_info['value']:
                        discovered['pre_filled'][field_info['name'] or field_info['id']] = field_info['value']
                    
                    discovered['text_areas'].append(field_info)
                    
                except Exception as e:
                    print(f"Error analyzing textarea: {e}")
            
            # Find select dropdowns
            selects = self.driver.find_elements(By.TAG_NAME, "select")
            for select in selects:
                try:
                    field_info = {
                        'tag': 'select',
                        'name': select.get_attribute('name'),
                        'id': select.get_attribute('id'),
                        'required': select.get_attribute('required') is not None,
                        'label': self.find_field_label(select),
                        'options': []
                    }
                    
                    # Get all options
                    options = select.find_elements(By.TAG_NAME, "option")
                    for option in options:
                        option_info = {
                            'value': option.get_attribute('value'),
                            'text': option.text,
                            'selected': option.is_selected()
                        }
                        field_info['options'].append(option_info)
                        
                        if option.is_selected():
                            discovered['pre_filled'][field_info['name'] or field_info['id']] = option_info['value']
                    
                    discovered['dropdowns'].append(field_info)
                    
                except Exception as e:
                    print(f"Error analyzing select field: {e}")
            
            # Find checkboxes and radio buttons
            checkboxes = self.driver.find_elements(By.XPATH, "//input[@type='checkbox' or @type='radio']")
            for checkbox in checkboxes:
                try:
                    field_info = {
                        'tag': 'input',
                        'type': checkbox.get_attribute('type'),
                        'name': checkbox.get_attribute('name'),
                        'id': checkbox.get_attribute('id'),
                        'value': checkbox.get_attribute('value'),
                        'checked': checkbox.is_selected(),
                        'required': checkbox.get_attribute('required') is not None,
                        'label': self.find_field_label(checkbox)
                    }
                    
                    if field_info['checked']:
                        discovered['pre_filled'][field_info['name'] or field_info['id']] = field_info['value']
                    
                    discovered['checkboxes'].append(field_info)
                    
                except Exception as e:
                    print(f"Error analyzing checkbox/radio: {e}")
            
            # Print summary
            print(f"📋 Discovered fields for listing {obid}:")
            print(f"   - {len(discovered['fields'])} input fields")
            print(f"   - {len(discovered['text_areas'])} text areas")
            print(f"   - {len(discovered['dropdowns'])} dropdowns")
            print(f"   - {len(discovered['checkboxes'])} checkboxes/radios")
            print(f"   - {len(discovered['pre_filled'])} pre-filled fields")
            
            # Save discovered fields to config
            if 'discovered_fields' not in self.config:
                self.config['discovered_fields'] = {}
            
            self.config['discovered_fields'][obid] = discovered
            
            return discovered
            
        except Exception as e:
            print(f"❌ Error analyzing form: {e}")
            return discovered

    def find_field_label(self, element):
        """Try to find the label for a form field"""
        try:
            # Try to find by label element
            element_id = element.get_attribute('id')
            if element_id:
                try:
                    label = self.driver.find_element(By.XPATH, f"//label[@for='{element_id}']")
                    return label.text.strip()
                except:
                    pass
            
            # Try to find parent with label text
            parent = element.find_element(By.XPATH, "./..")
            label_text = parent.text.strip()
            if label_text and len(label_text) < 100:
                return label_text
            
            # Try to find nearby text
            try:
                prev_sibling = element.find_element(By.XPATH, "./preceding-sibling::*[1]")
                if prev_sibling.text.strip():
                    return prev_sibling.text.strip()
            except:
                pass
            
            return element.get_attribute('placeholder') or element.get_attribute('name') or "Unknown"
            
        except:
            return "Unknown"

    def extract_listing_details_from_card(self, card, obid, saved_search_name="Unknown"):
        """Extract details directly from a listing card on the overview page"""
        try:
            # Initialize listing data
            listing_data = {
                'obid': obid,
                'title': 'N/A',
                'address': 'N/A',
                'price': 'N/A',
                'rooms': 'N/A',
                'sqm': 'N/A',
                'contact_name': 'N/A',
                'saved_search': saved_search_name
            }
            
            # Extract title from card
            try:
                title_selectors = [
                    ".//h2[@data-testid='headline']",
                    ".//h2[contains(@class, 'font-body-medium-bold')]",
                    ".//h2"
                ]
                for selector in title_selectors:
                    try:
                        title_element = card.find_element(By.XPATH, selector)
                        listing_data['title'] = title_element.text.strip()
                        break
                    except:
                        continue
            except:
                print(f"Could not find title in card for {obid}")
            
            # Extract address from card
            try:
                address_selectors = [
                    ".//div[@data-testid='hybridViewAddress']",
                    ".//div[contains(@class, 'font-ellipsis') and contains(text(), 'km')]",
                    ".//div[contains(text(), 'Berlin')]"
                ]
                for selector in address_selectors:
                    try:
                        address_element = card.find_element(By.XPATH, selector)
                        address_text = address_element.text.strip()
                        # Clean up the address (remove distance info)
                        if '|' in address_text:
                            address_text = address_text.split('|', 1)[1].strip()
                        listing_data['address'] = address_text
                        break
                    except:
                        continue
            except:
                print(f"Could not find address in card for {obid}")
            
            # Extract price, rooms, and sqm from listing card attributes FIRST
            try:
                # Look for the attributes container
                attributes_container = card.find_element(By.XPATH, ".//div[@data-testid='attributes']")
                
                # Find all dd elements with display-inline class that contain the values
                value_elements = attributes_container.find_elements(By.XPATH, ".//dd[contains(@class, 'display-inline')]")
                
                for element in value_elements:
                    text = element.text.strip()
                    if '€' in text:
                        listing_data['price'] = text
                    elif 'm²' in text:
                        listing_data['sqm'] = text
                    elif 'Zi.' in text or 'Zimmer' in text:
                        listing_data['rooms'] = text
                
            except Exception as e:
                print(f"Could not extract attributes from card for {obid}: {e}")
                # Fallback: try to find individual elements
                try:
                    # Try to find price
                    price_elements = card.find_elements(By.XPATH, ".//*[contains(text(), '€')]")
                    for elem in price_elements:
                        text = elem.text.strip()
                        if '€' in text and len(text) < 20:
                            listing_data['price'] = text
                            break
                    
                    # Try to find rooms
                    room_elements = card.find_elements(By.XPATH, ".//*[contains(text(), 'Zi.')]")
                    for elem in room_elements:
                        text = elem.text.strip()
                        if 'Zi.' in text:
                            listing_data['rooms'] = text
                            break
                    
                    # Try to find sqm
                    sqm_elements = card.find_elements(By.XPATH, ".//*[contains(text(), 'm²')]")
                    for elem in sqm_elements:
                        text = elem.text.strip()
                        if 'm²' in text:
                            listing_data['sqm'] = text
                            break
                except:
                    pass

            # Extract contact name - try from card first, then visit listing page if needed
            contact_found_on_card = False
            try:
                contact_selectors = [
                    ".//div[@data-qa='contactName']",
                    ".//*[contains(@class, 'contact') and contains(text(), 'Herr')]",
                    ".//*[contains(@class, 'contact') and contains(text(), 'Frau')]",
                    ".//*[contains(text(), 'Herr ')]",
                    ".//*[contains(text(), 'Frau ')]"
                ]
                for selector in contact_selectors:
                    try:
                        contact_element = card.find_element(By.XPATH, selector)
                        contact_text = contact_element.text.strip()
                        # Only save if it starts with "Herr " or "Frau " (indicating a person, not a company)
                        if contact_text.startswith('Herr ') or contact_text.startswith('Frau '):
                            listing_data['contact_name'] = contact_text
                            contact_found_on_card = True
                            break
                    except:
                        continue
            except:
                pass
            
            print(f"Extracted from card {obid}: Title='{listing_data['title'][:50]}...', Price='{listing_data['price']}', Rooms='{listing_data['rooms']}', Size='{listing_data['sqm']}', Contact='{listing_data['contact_name']}', Search='{saved_search_name}'")
            return listing_data
            
        except Exception as e:
            print(f"Error extracting details from card for {obid}: {e}")
            return {
                'obid': obid,
                'title': 'Error',
                'address': 'Error', 
                'price': 'Error',
                'rooms': 'Error',
                'sqm': 'Error',
                'contact_name': 'Error',
                'saved_search': saved_search_name
            }

    def extract_contact_and_apply(self, obid, listing_data=None):
        """Extract contact information and handle application in single page visit"""
        try:
            fast_mode = self.applications_db.get("settings", {}).get("fast_mode", False)
            
            # Check if already applied
            if self.is_already_applied(obid):
                if fast_mode:
                    print(f"✅ Already applied to {obid}")
                else:
                    print(f"✅ Already applied to listing {obid}, skipping...")
                return 'Already Applied'
            
            # Construct the detail page URL
            detail_url = f"https://www.immobilienscout24.de/expose/{obid}"
            
            # Store current URL to return to
            current_url = self.driver.current_url
            
            # Visit detail page with optimized wait time
            self.driver.get(detail_url)
            wait_time = 1.5 if fast_mode else 3
            time.sleep(wait_time)
            
            # Download listing page if enabled
            if self.applications_db.get("settings", {}).get("download_listings", True):
                self.download_listing_page(obid)
            
            # Extract contact name from detail page
            contact_name = 'N/A'
            try:
                contact_element = self.driver.find_element(By.XPATH, "//div[@data-qa='contactName']")
                contact_text = contact_element.text.strip()
                if contact_text.startswith('Herr ') or contact_text.startswith('Frau '):
                    contact_name = contact_text
            except:
                # Try alternative selectors on detail page
                try:
                    contact_elements = self.driver.find_elements(By.XPATH, "//*[contains(text(), 'Herr ') or contains(text(), 'Frau ')]")
                    for elem in contact_elements:
                        contact_text = elem.text.strip()
                        if contact_text.startswith('Herr ') or contact_text.startswith('Frau '):
                            contact_name = contact_text
                            break
                except:
                    pass
            
            # Now handle application form
            try:
                # Look for the specific "Nachricht" button
                message_button = None
                message_selectors = [
                    "//button[@data-qa='sendButton' and @data-testid='contact-button']",
                    "//button[contains(@class, 'button-primary') and contains(text(), 'Nachricht')]",
                    "//button[@data-testid='contact-button']",
                    "//button[@data-qa='sendButton']"
                ]
                
                for selector in message_selectors:
                    try:
                        message_button = self.driver.find_element(By.XPATH, selector)
                        if message_button.is_displayed() and message_button.is_enabled():
                            print(f"✅ Found Nachricht button for {obid}")
                            break
                    except:
                        continue
                
                if message_button:
                    # Click the message button
                    print(f"📝 Opening application form for {obid}...")
                    try:
                        message_button.click()
                    except:
                        self.driver.execute_script("arguments[0].click();", message_button)
                    
                    time.sleep(3)
                    
                    # Analyze the form that appears
                    discovered_fields = self.analyze_form_fields(obid)
                    
                    # Check for missing fields in our database
                    missing_fields = self.check_missing_fields(discovered_fields)
                    
                    # Get listing title for notifications
                    listing_title = "Unknown"
                    try:
                        # Try to find listing in collected_listings
                        for listing in self.collected_listings:
                            if listing.get('obid') == obid:
                                listing_title = listing.get('title', 'Unknown')
                                break
                    except:
                        pass
                    
                    if missing_fields:
                        print(f"⚠️ Missing fields found for listing {obid}:")
                        for field in missing_fields:
                            print(f"   - {field['name']} ({field['type']}): {field['label']}")
                        
                        # Automatically add missing fields to database with suggested values
                        auto_add_fields = self.applications_db.get("settings", {}).get("auto_add_fields", True)
                        if auto_add_fields:
                            print("🤖 Auto-adding missing fields to database...")
                            fields_added = 0
                            for field in missing_fields:
                                if self.add_missing_field_to_database(field):
                                    fields_added += 1
                            
                            if fields_added > 0:
                                print(f"✅ Added {fields_added} fields to database with suggested values")
                                # Save the updated database
                                self.save_applications_db()
                                
                                # Re-check missing fields after additions
                                updated_missing_fields = self.check_missing_fields(discovered_fields)
                                if updated_missing_fields:
                                    print(f"⚠️ Still missing {len(updated_missing_fields)} fields that need manual values")
                                    # Send Telegram notification about remaining missing fields
                                    self.notify_missing_fields(obid, updated_missing_fields, listing_title)
                                else:
                                    print("✅ All fields now covered in database!")
                                missing_fields = updated_missing_fields
                            else:
                                # Send Telegram notification about missing fields
                                self.notify_missing_fields(obid, missing_fields, listing_title)
                        else:
                            # Send Telegram notification about missing fields
                            self.notify_missing_fields(obid, missing_fields, listing_title)
                        
                        # Ask user if they want to provide missing information
                        if self.ask_user_for_missing_fields(missing_fields):
                            # Proceed with application
                            success = self.fill_and_submit_application(obid, discovered_fields, listing_data)
                            if success:
                                self.mark_as_applied(obid, discovered_fields, listing_data)
                                print(f"✅ Successfully applied to listing {obid}")
                                # Send success notification
                                test_mode = self.applications_db.get("settings", {}).get("test_mode", True)
                                self.notify_new_application(obid, listing_title, success=True, test_mode=test_mode)
                            else:
                                print(f"❌ Failed to apply to listing {obid}")
                                # Send failure notification
                                self.notify_new_application(obid, listing_title, success=False)
                        else:
                            print(f"⏭️ Skipping application for listing {obid}")
                    else:
                        # All required fields available, proceed with application
                        success = self.fill_and_submit_application(obid, discovered_fields, listing_data)
                        if success:
                            self.mark_as_applied(obid, discovered_fields, listing_data)
                            print(f"✅ Successfully applied to listing {obid}")
                            # Send success notification
                            test_mode = self.applications_db.get("settings", {}).get("test_mode", True)
                            self.notify_new_application(obid, listing_title, success=True, test_mode=test_mode)
                        else:
                            print(f"❌ Failed to apply to listing {obid}")
                            # Send failure notification
                            self.notify_new_application(obid, listing_title, success=False)
                    
                    # Try to close the dialog
                    try:
                        close_selectors = [
                            "//button[contains(@class, 'close')]",
                            "//button[contains(text(), 'Schließen')]",
                            "//button[contains(text(), 'Abbrechen')]",
                            "//*[@aria-label='Close' or @aria-label='Schließen']",
                            "//button[contains(@class, 'modal-close')]"
                        ]
                        for selector in close_selectors:
                            try:
                                close_button = self.driver.find_element(By.XPATH, selector)
                                if close_button.is_displayed():
                                    close_button.click()
                                    print(f"✅ Closed dialog for {obid}")
                                    break
                            except:
                                continue
                        else:
                            # Press ESC if no close button found
                            self.driver.find_element(By.TAG_NAME, "body").send_keys(Keys.ESCAPE)
                            print(f"⌨️ Pressed ESC to close dialog for {obid}")
                    except:
                        pass
                    
                    time.sleep(1)
                else:
                    print(f"❌ No Nachricht button found for {obid}")
                    
            except Exception as e:
                print(f"❌ Error processing application form for {obid}: {e}")
            
            # Return to the listings page
            self.driver.get(current_url)
            time.sleep(1)
            
            return contact_name
            
        except Exception as e:
            print(f"Could not process listing {obid}: {e}")
            # Try to return to current_url if it exists
            try:
                if 'current_url' in locals():
                    self.driver.get(current_url)
                    time.sleep(1)
            except:
                pass
            return 'N/A'

    def print_summary(self):
        """Print a summary of all collected listings"""
        print("\n" + "="*80)
        print("SUMMARY OF FOUND LISTINGS")
        print("="*80)
        
        if not self.collected_listings:
            print("No listings were collected.")
            return
        
        # Remove duplicates based on obid
        unique_listings = []
        seen_obids = set()
        for listing in self.collected_listings:
            if listing['obid'] not in seen_obids:
                unique_listings.append(listing)
                seen_obids.add(listing['obid'])
        
        for i, listing in enumerate(unique_listings, 1):
            print(f"\n{i}. LISTING ID: {listing['obid']}")
            print(f"   Title: {listing['title']}")
            print(f"   Address: {listing['address']}")
            print(f"   Price: {listing['price']}")
            print(f"   Rooms: {listing['rooms']}")
            print(f"   Size: {listing['sqm']}")
            print(f"   Contact: {listing.get('contact_name', 'N/A')}")
            print(f"   Found in: {listing.get('saved_search', 'Unknown')}")
            print("-" * 60)
        
        print(f"\nTotal unique listings found: {len(unique_listings)}")
        if len(self.collected_listings) > len(unique_listings):
            print(f"(Found {len(self.collected_listings) - len(unique_listings)} duplicates that were removed)")
        print("="*80)

    def login(self):
        """Check login status and guide user through login if needed"""
        print("\n" + "="*60)
        print("🔐 CHECKING IMMOSCOUT24 LOGIN STATUS")
        print("="*60)
        
        try:
            # Navigate to ImmoScout24 dashboard
            print("📍 Navigating to ImmoScout24 dashboard...")
            self.driver.get("https://www.immobilienscout24.de/meinkonto/dashboard/")
            time.sleep(3)
            
            # Check if already logged in
            page_source = self.driver.page_source.lower()
            
            if "willkommen" in page_source or "abmelden" in page_source or "mein konto" in page_source:
                print("✅ Already logged in to ImmoScout24!")
                return True
            
            # Not logged in - guide user through login
            print("❌ Not logged in to ImmoScout24")
            print("\n" + "="*60)
            print("🚪 LOGIN REQUIRED")
            print("="*60)
            print("Please follow these steps:")
            print("1. 🌐 A Chrome browser window should be open")
            print("2. 🔑 Navigate to https://www.immobilienscout24.de and log in")
            print("3. ✅ Once logged in, return here and press ENTER to continue")
            print("4. ❌ Or press 'q' + ENTER to quit")
            print("-" * 60)
            
            # Open ImmoScout24 login page in the browser
            self.driver.get("https://www.immobilienscout24.de")
            
            # Wait for user to login
            while True:
                user_input = input("👤 Press ENTER after logging in (or 'q' to quit): ").strip().lower()
                
                if user_input == 'q':
                    print("🚪 Exiting...")
                    return False
                
                # Check login status again
                print("🔄 Checking login status...")
                self.driver.get("https://www.immobilienscout24.de/meinkonto/dashboard/")
                time.sleep(2)
                
                page_source = self.driver.page_source.lower()
                if "willkommen" in page_source or "abmelden" in page_source or "mein konto" in page_source:
                    print("✅ Login successful!")
                    print("="*60)
                    return True
                else:
                    print("❌ Still not logged in. Please log in and try again.")
                    print("💡 Make sure you're on https://www.immobilienscout24.de and logged in")
        
        except Exception as e:
            print(f"❌ Error during login check: {e}")
            return False

    def find_savedsearch_buttons(self):
        """Find and process saved search buttons"""
        scraping_logger.info("Starting saved search processing")
        
        try:
            scraping_logger.debug("Navigating to saved searches page")
            self.driver.get("https://www.immobilienscout24.de/savedsearch/myscout/manage/")
            time.sleep(4)
            
            buttons = self.driver.find_elements(By.XPATH, "//button[contains(@data-testid, 'savedsearch') and @data-href]")
            scraping_logger.info(f"Found {len(buttons)} saved search buttons")
            print(f"Found {len(buttons)} savedsearch buttons.")
            
            if not buttons:
                print("No saved search buttons found. Make sure you have saved searches configured.")
                return
            
            # Also find the saved search name elements
            name_elements = self.driver.find_elements(By.XPATH, "//div[@data-testid='saved-search-actions']")
            print(f"Found {len(name_elements)} saved search name elements.")
            
            # Collect all button data and corresponding names
            button_data = []
            for i, btn in enumerate(buttons):
                try:
                    data_href = btn.get_attribute("data-href")
                    data_testid = btn.get_attribute("data-testid")
                    button_text = btn.text
                    
                    # Try to get the corresponding saved search name
                    saved_search_name = f"Saved Search {i + 1}"  # Default fallback
                    if i < len(name_elements):
                        try:
                            saved_search_name = name_elements[i].text.strip()
                            if not saved_search_name:  # If empty, use fallback
                                saved_search_name = f"Saved Search {i + 1}"
                        except:
                            pass
                    
                    if data_href:
                        button_data.append({
                            "href": data_href,
                            "testid": data_testid,
                            "button_text": button_text,
                            "saved_search_name": saved_search_name
                        })
                except Exception as e:
                    print(f"Error collecting button data: {e}")
                    continue
            
            print(f"Successfully collected data for {len(button_data)} saved searches.")
            
            # Now process each saved search
            for btn_index, btn_data in enumerate(button_data):
                try:
                    saved_search_name = btn_data["saved_search_name"]
                    scraping_logger.info(f"Processing saved search {btn_index + 1}/{len(button_data)}: '{saved_search_name}'")
                    print(f"\n--- Processing saved search {btn_index + 1}/{len(button_data)}: '{saved_search_name}' ---")
                    print("data-testid:", btn_data["testid"])
                    print("data-href:", btn_data["href"])
                    print("button text:", btn_data["button_text"])
                    print("saved search name:", saved_search_name)
                    
                    url = "https://www.immobilienscout24.de" + btn_data["href"]
                    self.driver.get(url)
                    time.sleep(4)  # Wait for page to load
                    
                    # Scroll down to ensure all listings are loaded (lazy loading)
                    print("Scrolling to load all listings...")
                    self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                    time.sleep(2)
                    self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                    time.sleep(2)

                    # Find all listing-card divs on the new page with multiple selectors
                    listing_cards = []
                    
                    # Try different selectors to catch all listing types
                    selectors_to_try = [
                        "//div[@data-obid and contains(@class, 'listing-card')]",
                        "//div[@data-obid]",
                        "//article[@data-obid]",
                        "//*[@data-obid]"
                    ]
                    
                    for selector in selectors_to_try:
                        found_cards = self.driver.find_elements(By.XPATH, selector)
                        if found_cards:
                            # Remove duplicates by checking obid
                            existing_obids = {card.get_attribute("data-obid") for card in listing_cards}
                            for card in found_cards:
                                obid = card.get_attribute("data-obid")
                                if obid and obid not in existing_obids:
                                    listing_cards.append(card)
                                    existing_obids.add(obid)
                    
                    print(f"Found {len(listing_cards)} total listing cards using all selectors.")

                    if not listing_cards:
                        print("No listing cards found with any selector. Checking page source...")
                        # Debug: check what's actually on the page
                        page_source = self.driver.page_source
                        if "data-obid" in page_source:
                            print("Page contains data-obid attributes, but elements not found by selectors")
                            # Try to find by text content
                            potential_cards = self.driver.find_elements(By.XPATH, "//*[contains(@class, 'listing') or contains(@class, 'card')]")
                            print(f"Found {len(potential_cards)} potential card elements")
                        else:
                            print("Page does not contain data-obid attributes")
                        continue
                    
                    # Check for pagination and process all pages
                    total_processed = 0
                    page_number = 1
                    
                    while True:
                        scraping_logger.info(f"Processing page {page_number} for saved search '{saved_search_name}' - found {len(listing_cards)} listings")
                        print(f"\n--- Processing page {page_number} ---")
                        
                        # Process current page listings
                        try:
                            current_page_processed = self.process_listings_on_page(listing_cards, saved_search_name)
                            if current_page_processed is not None:
                                total_processed += current_page_processed
                                scraping_logger.info(f"Page {page_number}: Successfully processed {current_page_processed} listings")
                            else:
                                print("Warning: process_listings_on_page returned None")
                                scraping_logger.warning(f"Page {page_number}: process_listings_on_page returned None")
                                current_page_processed = 0
                        except Exception as e:
                            scraping_logger.error(f"Error processing listings on page {page_number}: {str(e)}")
                            error_logger.error(f"Error in process_listings_on_page for saved search '{saved_search_name}', page {page_number}", exc_info=True)
                            current_page_processed = 0
                        
                        # Check for next page
                        try:
                            next_button = self.driver.find_element(By.XPATH, "//a[contains(@class, 'next') or contains(text(), 'Weiter') or contains(@aria-label, 'next')]")
                            if next_button.is_enabled():
                                print(f"Found next page button, navigating to page {page_number + 1}...")
                                next_button.click()
                                time.sleep(4)
                                
                                # Scroll and reload listings for new page
                                self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                                time.sleep(2)
                                
                                # Get new listing cards for the next page
                                listing_cards = []
                                for selector in selectors_to_try:
                                    found_cards = self.driver.find_elements(By.XPATH, selector)
                                    if found_cards:
                                        existing_obids = {card.get_attribute("data-obid") for card in listing_cards}
                                        for card in found_cards:
                                            obid = card.get_attribute("data-obid")
                                            if obid and obid not in existing_obids:
                                                listing_cards.append(card)
                                                existing_obids.add(obid)
                                
                                page_number += 1
                            else:
                                print("Next page button is disabled, no more pages")
                                break
                        except:
                            print("No next page button found, this is the last page")
                            break
                    
                    scraping_logger.info(f"Processed {total_processed} listings across {page_number} page(s) for saved search '{saved_search_name}'")
                    print(f"Processed {total_processed} listings across {page_number} page(s)")
                
                except Exception as e:
                    error_msg = f"Error processing saved search {btn_index + 1} ('{saved_search_name}'): {e}"
                    print(error_msg)
                    scraping_logger.error(error_msg)
                    error_logger.error(f"Exception in saved search processing for '{saved_search_name}'", exc_info=True)
                    log_error_with_context(error_logger, "Saved search processing failed", 
                                         context={'saved_search_name': saved_search_name, 'btn_index': btn_index, 
                                                'total_button_data': len(button_data)}, error=e)
                    continue
        
        except Exception as e:
            print(f"Error in find_savedsearch_buttons: {e}")

    def process_listings_on_page(self, listing_cards, saved_search_name="Unknown"):
        """Process all listings on the current page"""
        scraping_logger.info(f"Starting to process {len(listing_cards)} listings on page for '{saved_search_name}'")
        processed_count = 0
        
        # Store the main window handle before processing
        main_window = self.driver.current_window_handle
        
        # First pass: Extract basic data (title, address, price, rooms, sqm) from cards
        basic_listings = []
        for i, card in enumerate(listing_cards):
            try:
                obid = card.get_attribute("data-obid")
                if obid:
                    print(f"Processing listing {i+1}/{len(listing_cards)} with data-obid: {obid}")
                    
                    # Extract basic details from the card
                    listing_data = self.extract_listing_details_from_card(card, obid, saved_search_name)
                    basic_listings.append(listing_data)
                    processed_count += 1
                    
            except Exception as e:
                print(f"Error processing listing {i+1}: {e}")
        
        # Second pass: Extract contact information and process applications
        print(f"\n🎯 Processing contact information and applications for {len(basic_listings)} listings...")
        
        for i, listing in enumerate(basic_listings):
            if listing['contact_name'] == 'N/A':
                print(f"\nProcessing {i+1}/{len(basic_listings)}: {listing['obid']}")
                contact_name = self.extract_contact_and_apply(listing['obid'], listing)
                listing['contact_name'] = contact_name
            else:
                # Still check if we should apply even if contact was found on card
                if not self.is_already_applied(listing['obid']):
                    print(f"\nProcessing application for {i+1}/{len(basic_listings)}: {listing['obid']}")
                    self.extract_contact_and_apply(listing['obid'], listing)
            
            # Add to collected listings
            self.collected_listings.append(listing)
        
        scraping_logger.info(f"Completed processing {processed_count} listings on page for '{saved_search_name}'")
        print(f"Completed processing {processed_count} listings on this page")
        return processed_count
        
    def run_continuous_monitoring(self):
        """Run continuous monitoring for new listings"""
        main_logger.info("Starting continuous monitoring system")
        
        check_interval = self.applications_db.get("settings", {}).get("check_interval_minutes", 30)
        fast_mode = self.applications_db.get("settings", {}).get("fast_mode", False)
        test_mode = self.applications_db.get('settings', {}).get('test_mode', True)
        
        main_logger.info(f"Monitoring configuration: interval={check_interval}min, fast_mode={fast_mode}, test_mode={test_mode}")
        
        print(f"\n🔄 STARTING CONTINUOUS MONITORING")
        print("=" * 60)
        print(f"⏰ Check interval: {check_interval} minutes")
        print(f"⚡ Fast mode: {'ON' if fast_mode else 'OFF'}")
        print(f"🧪 Test mode: {test_mode}")
        print("Press Ctrl+C to stop monitoring")
        print("=" * 60)
        
        # Log to web interface
        log_to_web('INFO', f"Starting continuous monitoring - Check interval: {check_interval} minutes")
        
        cycle_count = 0
        
        try:
            while True:
                cycle_count += 1
                start_time = datetime.now()
                main_logger.info(f"Starting monitoring cycle #{cycle_count}")
                
                print(f"\n🔄 CYCLE #{cycle_count} - {start_time.strftime('%H:%M:%S')}")
                print("-" * 40)
                
                # Log to web interface
                log_to_web('INFO', f"Starting monitoring cycle #{cycle_count}")
                
                # Clear previous listings for this cycle
                self.collected_listings = []
                
                try:
                    # Process saved searches with speed optimization
                    if fast_mode:
                        main_logger.info("Running in fast mode")
                        print("⚡ Fast checking for new listings...")
                        log_to_web('INFO', "Fast mode: Checking for new listings...")
                    else:
                        main_logger.info("Running standard monitoring")
                        print("🔍 Checking for new listings...")
                        log_to_web('INFO', "Checking for new listings...")
                    
                    self.find_savedsearch_buttons()
                    
                    # Count new listings found this cycle
                    new_listings = [listing for listing in self.collected_listings 
                                  if not self.is_already_applied(listing['obid'])]
                    
                    cycle_duration = (datetime.now() - start_time).total_seconds()
                    log_performance(f"Monitoring cycle #{cycle_count}", cycle_duration, f"Found {len(new_listings)} new listings")
                    
                    if new_listings:
                        main_logger.info(f"Found {len(new_listings)} new listings in cycle #{cycle_count}")
                        print(f"🆕 Found {len(new_listings)} new listings! (scan took {cycle_duration:.1f}s)")
                        self.print_summary()
                    else:
                        main_logger.debug(f"No new listings found in cycle #{cycle_count}")
                        print(f"✅ No new listings (scan took {cycle_duration:.1f}s)")
                    
                except Exception as e:
                    cycle_duration = (datetime.now() - start_time).total_seconds()
                    log_error_with_context(e, f"Monitoring cycle #{cycle_count}", {"duration": cycle_duration})
                    main_logger.error(f"Error in monitoring cycle #{cycle_count}: {str(e)}")
                    print(f"❌ Error in cycle #{cycle_count}: {str(e)}")
                    log_to_web('ERROR', f"Monitoring cycle #{cycle_count} failed: {str(e)}")
                
                # Calculate next check time
                next_check = start_time.timestamp() + check_interval * 60
                next_check_time = datetime.fromtimestamp(next_check).strftime('%H:%M:%S')
                
                print(f"⏰ Next check at: {next_check_time} (in {check_interval} min)")
                main_logger.debug(f"Next monitoring cycle scheduled for {next_check_time}")
                
                # Optimized waiting with periodic status updates
                if fast_mode and check_interval > 5:
                    # In fast mode, show countdown for longer intervals
                    remaining_seconds = check_interval * 60
                    while remaining_seconds > 0:
                        if remaining_seconds % 60 == 0:  # Show every minute
                            minutes_left = remaining_seconds // 60
                            print(f"⏳ {minutes_left} minutes remaining...")
                        time.sleep(1)
                        remaining_seconds -= 1
                else:
                    # Regular sleep for short intervals
                    time.sleep(check_interval * 60)
                
        except KeyboardInterrupt:
            print(f"\n\n⏹️ Monitoring stopped by user after {cycle_count} cycles")
            return

    def print_applied_summary(self):
        """Print summary of applied listings"""
        applied_listings = self.applications_db.get("applied_listings", {})
        
        if not applied_listings:
            print("No applications submitted yet.")
            return
        
        print(f"\n📊 APPLIED LISTINGS SUMMARY")
        print("=" * 60)
        
        test_mode_count = 0
        production_count = 0
        
        for obid, app_data in applied_listings.items():
            test_mode = app_data.get("test_mode", True)
            applied_date = app_data.get("applied_date", "Unknown")
            
            if test_mode:
                test_mode_count += 1
            else:
                production_count += 1
            
            mode_text = "🧪 TEST" if test_mode else "🚀 PROD"
            print(f"{mode_text} | {obid} | {applied_date}")
        
        print("-" * 60)
        print(f"Total: {len(applied_listings)} applications")
        print(f"Test mode: {test_mode_count} | Production: {production_count}")
        print("=" * 60)

    def manage_field_database(self):
        """Interactive field database management"""
        while True:
            print(f"\n📝 FIELD DATABASE MANAGEMENT")
            print("=" * 40)
            
            # Get stats
            general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
            total_fields = len(general_fields)
            auto_added_fields = sum(1 for field in general_fields.values() if field.get("auto_added", False))
            
            print(f"📊 Current database stats:")
            print(f"   Total fields: {total_fields}")
            print(f"   Auto-added fields: {auto_added_fields}")
            print(f"   Manual fields: {total_fields - auto_added_fields}")
            
            auto_add_enabled = self.applications_db.get("settings", {}).get("auto_add_fields", True)
            print(f"   Auto-add setting: {'ON' if auto_add_enabled else 'OFF'}")
            
            print(f"\nOptions:")
            print("1. 📋 View all fields")
            print("2. 🔍 Search for specific field")
            print("3. ➕ Add new field manually")
            print("4. ✏️ Edit existing field")
            print("5. 🗑️ Delete field")
            print("6. ⚙️ Toggle auto-add fields setting")
            print("7. 🧹 Clean auto-added fields")
            print("8. 🔙 Return to main menu")
            
            choice = input("\n👤 Select option (1-8): ").strip()
            
            if choice == "1":
                self.view_all_fields()
            elif choice == "2":
                self.search_field()
            elif choice == "3":
                self.add_field_manually()
            elif choice == "4":
                self.edit_field()
            elif choice == "5":
                self.delete_field()
            elif choice == "6":
                self.toggle_auto_add_fields()
            elif choice == "7":
                self.clean_auto_added_fields()
            elif choice == "8":
                break
            else:
                print("Please enter 1, 2, 3, 4, 5, 6, 7, or 8")

    def view_all_fields(self):
        """Display all fields in the database"""
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        
        if not general_fields:
            print("\n📭 No fields in database yet!")
            return
        
        print(f"\n📋 ALL FIELDS ({len(general_fields)} total)")
        print("=" * 60)
        
        for field_name, field_data in sorted(general_fields.items()):
            auto_added = "🤖" if field_data.get("auto_added", False) else "👤"
            field_type = field_data.get("type", "unknown")
            value = field_data.get("value", "")
            label = field_data.get("label", "")
            
            # Truncate long values
            if len(str(value)) > 40:
                value = str(value)[:37] + "..."
            
            print(f"{auto_added} {field_name} ({field_type})")
            print(f"   Label: {label}")
            print(f"   Value: {value}")
            print()

    def search_field(self):
        """Search for a specific field"""
        search_term = input("\n🔍 Enter field name or label to search: ").strip().lower()
        if not search_term:
            return
        
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        matches = []
        
        for field_name, field_data in general_fields.items():
            if (search_term in field_name.lower() or 
                search_term in field_data.get("label", "").lower()):
                matches.append((field_name, field_data))
        
        if matches:
            print(f"\n🎯 Found {len(matches)} matches:")
            print("=" * 40)
            for field_name, field_data in matches:
                auto_added = "🤖" if field_data.get("auto_added", False) else "👤"
                print(f"{auto_added} {field_name}: {field_data.get('value', '')}")
        else:
            print(f"\n❌ No fields found matching '{search_term}'")

    def add_field_manually(self):
        """Add a new field manually"""
        print(f"\n➕ ADD NEW FIELD")
        print("=" * 30)
        
        field_name = input("Field name: ").strip()
        if not field_name:
            print("❌ Field name cannot be empty")
            return
        
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        if field_name in general_fields:
            print(f"❌ Field '{field_name}' already exists")
            return
        
        field_label = input("Field label: ").strip()
        field_value = input("Field value: ").strip()
        
        print("Field type:")
        print("1. input")
        print("2. select")
        print("3. textarea")
        print("4. checkbox")
        
        type_choice = input("Select type (1-4): ").strip()
        type_map = {"1": "input", "2": "select", "3": "textarea", "4": "checkbox"}
        field_type = type_map.get(type_choice, "input")
        
        # Add the field
        general_fields[field_name] = {
            "value": field_value,
            "label": field_label,
            "type": field_type,
            "auto_added": False,
            "added_date": str(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        }
        
        self.save_applications_db()
        print(f"✅ Added field '{field_name}' successfully!")

    def edit_field(self):
        """Edit an existing field"""
        field_name = input("\n✏️ Enter field name to edit: ").strip()
        if not field_name:
            return
        
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        if field_name not in general_fields:
            print(f"❌ Field '{field_name}' not found")
            return
        
        field_data = general_fields[field_name]
        print(f"\nCurrent field data:")
        print(f"Label: {field_data.get('label', '')}")
        print(f"Value: {field_data.get('value', '')}")
        print(f"Type: {field_data.get('type', '')}")
        
        new_value = input(f"\nNew value (current: {field_data.get('value', '')}): ").strip()
        if new_value:
            field_data["value"] = new_value
            self.save_applications_db()
            print(f"✅ Updated field '{field_name}' successfully!")

    def delete_field(self):
        """Delete a field from the database"""
        field_name = input("\n🗑️ Enter field name to delete: ").strip()
        if not field_name:
            return
        
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        if field_name not in general_fields:
            print(f"❌ Field '{field_name}' not found")
            return
        
        confirm = input(f"⚠️ Are you sure you want to delete '{field_name}'? (y/n): ").strip().lower()
        if confirm in ['y', 'yes']:
            del general_fields[field_name]
            self.save_applications_db()
            print(f"✅ Deleted field '{field_name}' successfully!")
        else:
            print("❌ Deletion cancelled")

    def toggle_auto_add_fields(self):
        """Toggle the auto-add fields setting"""
        current = self.applications_db.get("settings", {}).get("auto_add_fields", True)
        new_setting = not current
        
        self.applications_db.setdefault("settings", {})["auto_add_fields"] = new_setting
        self.save_applications_db()
        
        status = "ON" if new_setting else "OFF"
        print(f"✅ Auto-add fields setting changed to: {status}")

    def clean_auto_added_fields(self):
        """Remove all auto-added fields"""
        general_fields = self.applications_db.get("general_form_fields", {}).get("common_fields", {})
        auto_added_fields = [name for name, data in general_fields.items() if data.get("auto_added", False)]
        
        if not auto_added_fields:
            print("\n📭 No auto-added fields to clean!")
            return
        
        print(f"\n🧹 Found {len(auto_added_fields)} auto-added fields:")
        for field_name in auto_added_fields[:10]:  # Show first 10
            print(f"   - {field_name}")
        if len(auto_added_fields) > 10:
            print(f"   ... and {len(auto_added_fields) - 10} more")
        
        confirm = input(f"\n⚠️ Delete all {len(auto_added_fields)} auto-added fields? (y/n): ").strip().lower()
        if confirm in ['y', 'yes']:
            for field_name in auto_added_fields:
                del general_fields[field_name]
            
            self.save_applications_db()
            print(f"✅ Cleaned {len(auto_added_fields)} auto-added fields!")
        else:
            print("❌ Cleaning cancelled")

    def close(self):
        self.driver.quit()

# Example usage:
if __name__ == "__main__":
    print("🏠 ImmoMate - Automated ImmoScout24 Application System")
    print("=" * 60)
    
    try:
        manipulator = ImmoScoutWebManipulator(remote_debugging_port=9222)
        
        # Check login and proceed only if logged in
        if manipulator.login():
            
            # Show current settings
            test_mode = manipulator.applications_db.get("settings", {}).get("test_mode", True)
            interval = manipulator.applications_db.get("settings", {}).get("check_interval_minutes", 30)
            
            print(f"\n⚙️ CURRENT SETTINGS")
            print("=" * 40)
            print(f"🧪 Test Mode: {'ON' if test_mode else 'OFF'}")
            print(f"⏰ Check Interval: {interval} minutes")
            print(f"📁 Download Listings: {'ON' if manipulator.applications_db.get('settings', {}).get('download_listings', True) else 'OFF'}")
            
            # Show applied listings summary
            manipulator.print_applied_summary()
            
            # Check if auto-start is enabled
            auto_start = manipulator.applications_db.get("settings", {}).get("auto_start", False)
            
            if auto_start:
                print(f"\n🚀 AUTO-STARTING CONTINUOUS MONITORING")
                print("=" * 50)
                print(f"⚡ Fast mode enabled - checking every {interval} minutes")
                print(f"🧪 Test mode: {test_mode}")
                print("Press Ctrl+C to stop monitoring")
                print("=" * 50)
                manipulator.run_continuous_monitoring()
            else:
                # Ask user what they want to do
                print(f"\n🎯 OPERATION MODE SELECTION")
                print("=" * 40)
                print("1. 🔄 Start continuous monitoring (recommended)")
                print("2. 🔍 Single scan for new listings")
                print("3. 📊 View applied listings only")
                print("4. ⚙️ Change settings")
                print("5. 🤖 Setup Telegram notifications")
                print("6. 📝 Manage field database")
                
                while True:
                    choice = input("\n👤 Select option (1-6): ").strip()
                    
                    if choice == "1":
                        print("\n🔄 Starting continuous monitoring mode...")
                        manipulator.run_continuous_monitoring()
                        break
                    elif choice == "2":
                        print("\n� Performing single scan...")
                        manipulator.find_savedsearch_buttons()
                        manipulator.print_summary()
                        break
                    elif choice == "3":
                        manipulator.print_applied_summary()
                        break
                    elif choice == "4":
                        print("\n⚙️ Settings can be modified in applications_db.json")
                        print("Current settings:")
                        print(f"  - test_mode: {test_mode}")
                        print(f"  - check_interval_minutes: {interval}")
                        auto_add_fields = manipulator.applications_db.get("settings", {}).get("auto_add_fields", True)
                        print(f"  - auto_add_fields: {'ON' if auto_add_fields else 'OFF'}")
                        break
                    elif choice == "5":
                        print("\n🤖 Setting up Telegram notifications...")
                        manipulator.setup_telegram_bot()
                        break
                    elif choice == "6":
                        print("\n📝 Managing field database...")
                        manipulator.manage_field_database()
                        break
                    else:
                        print("Please enter 1, 2, 3, 4, 5, or 6")
            
        else:
                        print("🚪 Exiting due to login failure or user request.")
        
        # Close the browser
        print("\n🔒 Closing browser connection...")
        manipulator.close()
        
    except KeyboardInterrupt:
        print("\n\n⏹️ Script interrupted by user (Ctrl+C)")
        print("🔒 Closing browser connection...")
        try:
            manipulator.close()
        except:
            pass
    except Exception as e:
        print(f"\n❌ An error occurred: {e}")
        # Send error notification via Telegram
        try:
            manipulator.notify_error(str(e), "Main Application")
        except:
            pass
        print("🔒 Closing browser connection...")
        try:
            manipulator.close()
        except:
            pass