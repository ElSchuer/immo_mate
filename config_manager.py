"""
Configuration Manager for ImmoMate
Handles loading and saving configuration settings from config.json
"""

import json
import os
from datetime import datetime
from typing import Dict, Any, Optional


class ConfigManager:
    """Configuration manager for ImmoMate settings"""
    
    def __init__(self, config_file: str = "config.json"):
        self.config_file = config_file
        self._config = None
        self._ensure_config_exists()
    
    def _ensure_config_exists(self):
        """Ensure config file exists with default values"""
        if not os.path.exists(self.config_file):
            self._create_default_config()
    
    def _create_default_config(self):
        """Create default configuration file"""
        default_config = {
            "settings": {
                "auto_add_fields": True,
                "auto_apply": True,
                "auto_start": True,
                "check_interval_minutes": 2,
                "download_listings": True,
                "fail_on_missing_fields": True,
                "fast_mode": True,
                "telegram": {
                    "bot_token": "",
                    "chat_id": "",
                    "enabled": False,
                    "notify_errors": True,
                    "notify_missing_fields": True,
                    "notify_new_applications": True
                },
                "test_mode": True,
                "text_substitution": {
                    "no_contact": "Sehr geehrte Damen und Herren",
                    "male_prefix": "Sehr geehrter Herr",
                    "female_prefix": "Sehr geehrte Frau"
                },
                "application_text": {
                    "message": "Sehr geehrte Damen und Herren,\n\nhiermit möchte ich mich um die ausgeschriebene Wohnung bewerben.\n\nIch bin eine zuverlässige und ruhige Person, die großen Wert auf ein gepflegtes Wohnumfeld legt. Bei Fragen stehe ich Ihnen gerne zur Verfügung.\n\nÜber eine positive Rückmeldung würde ich mich sehr freuen.\n\nMit freundlichen Grüßen\nLars Schürmann"
                }
            },
            "last_updated": datetime.now().isoformat(),
            "version": "1.0"
        }
        
        self._save_config(default_config)
    
    def load_config(self) -> Dict[str, Any]:
        """Load configuration from file"""
        try:
            with open(self.config_file, 'r', encoding='utf-8') as f:
                self._config = json.load(f)
                return self._config
        except FileNotFoundError:
            self._create_default_config()
            return self.load_config()
        except json.JSONDecodeError as e:
            print(f"Error parsing config file: {e}")
            # Create backup of corrupted file
            backup_file = f"{self.config_file}.backup.{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            if os.path.exists(self.config_file):
                os.rename(self.config_file, backup_file)
                print(f"Corrupted config backed up to: {backup_file}")
            
            self._create_default_config()
            return self.load_config()
        except Exception as e:
            print(f"Error loading config: {e}")
            return {"settings": {}}
    
    def save_config(self, config: Dict[str, Any]) -> bool:
        """Save configuration to file"""
        try:
            # Add metadata
            config["last_updated"] = datetime.now().isoformat()
            if "version" not in config:
                config["version"] = "1.0"
            
            return self._save_config(config)
        except Exception as e:
            print(f"Error saving config: {e}")
            return False
    
    def _save_config(self, config: Dict[str, Any]) -> bool:
        """Internal method to save config to file"""
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=2, ensure_ascii=False)
            self._config = config
            return True
        except Exception as e:
            print(f"Error writing config file: {e}")
            return False
    
    def get_setting(self, key: str, default: Any = None) -> Any:
        """Get a specific setting value"""
        if not self._config:
            self.load_config()
        
        keys = key.split('.')
        value = self._config.get('settings', {})
        
        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default
        
        return value
    
    def set_setting(self, key: str, value: Any) -> bool:
        """Set a specific setting value"""
        if not self._config:
            self.load_config()
        
        if 'settings' not in self._config:
            self._config['settings'] = {}
        
        keys = key.split('.')
        current = self._config['settings']
        
        # Navigate to the parent of the target key
        for k in keys[:-1]:
            if k not in current:
                current[k] = {}
            current = current[k]
        
        # Set the value
        current[keys[-1]] = value
        
        # Save the config
        return self.save_config(self._config)
    
    def get_telegram_settings(self) -> Dict[str, Any]:
        """Get telegram settings"""
        return self.get_setting('telegram', {})
    
    def update_telegram_settings(self, telegram_config: Dict[str, Any]) -> bool:
        """Update telegram settings"""
        if not self._config:
            self.load_config()
        
        if 'settings' not in self._config:
            self._config['settings'] = {}
        
        self._config['settings']['telegram'] = telegram_config
        return self.save_config(self._config)
    
    def migrate_from_applications_db(self, applications_db_path: str) -> bool:
        """Migrate settings from applications_db.json to config.json"""
        try:
            if not os.path.exists(applications_db_path):
                print(f"Applications DB file not found: {applications_db_path}")
                return False
            
            with open(applications_db_path, 'r', encoding='utf-8') as f:
                app_db = json.load(f)
            
            # Load current config
            current_config = self.load_config()
            migrated = False
            
            # Migrate settings if they exist
            if 'settings' in app_db:
                current_config['settings'].update(app_db['settings'])
                migrated = True
                print("Settings migrated from applications_db.json")
            
            # Migrate application text (message)
            general_fields = app_db.get('general_form_fields', {}).get('common_fields', {})
            message_field = general_fields.get('message', {})
            if message_field.get('value'):
                if 'application_text' not in current_config['settings']:
                    current_config['settings']['application_text'] = {}
                current_config['settings']['application_text']['message'] = message_field['value']
                migrated = True
                print("Application message text migrated from applications_db.json")
            
            if migrated:
                # Save the migrated config
                if self.save_config(current_config):
                    print("Configuration migrated successfully from applications_db.json")
                    return True
                else:
                    print("Failed to save migrated configuration")
                    return False
            else:
                print("No settings or application text found to migrate")
                return False
                
        except Exception as e:
            print(f"Error during migration: {e}")
            return False
    
    def sync_application_text_to_db(self, applications_db_path: str) -> bool:
        """Sync application text from config to applications_db.json"""
        try:
            if not os.path.exists(applications_db_path):
                print(f"Applications DB file not found: {applications_db_path}")
                return False
            
            # Get application text from config
            app_text = self.get_setting('application_text', {})
            message_text = app_text.get('message', '')
            
            if not message_text:
                return True  # Nothing to sync
            
            # Load applications_db.json
            with open(applications_db_path, 'r', encoding='utf-8') as f:
                app_db = json.load(f)
            
            # Ensure structure exists
            if 'general_form_fields' not in app_db:
                app_db['general_form_fields'] = {}
            if 'common_fields' not in app_db['general_form_fields']:
                app_db['general_form_fields']['common_fields'] = {}
            
            # Update message field
            app_db['general_form_fields']['common_fields']['message'] = {
                "name": "message",
                "required": False,
                "type": "textarea",
                "value": message_text
            }
            
            # Save updated applications_db.json
            with open(applications_db_path, 'w', encoding='utf-8') as f:
                json.dump(app_db, f, indent=2, ensure_ascii=False)
            
            print("Application text synced to applications_db.json")
            return True
            
        except Exception as e:
            print(f"Error syncing application text to applications_db.json: {e}")
            return False
    
    def remove_settings_from_applications_db(self, applications_db_path: str) -> bool:
        """Remove settings from applications_db.json after migration"""
        try:
            if not os.path.exists(applications_db_path):
                return False
            
            with open(applications_db_path, 'r', encoding='utf-8') as f:
                app_db = json.load(f)
            
            # Remove settings if they exist
            if 'settings' in app_db:
                del app_db['settings']
                
                # Save the cleaned applications_db.json
                with open(applications_db_path, 'w', encoding='utf-8') as f:
                    json.dump(app_db, f, indent=2, ensure_ascii=False)
                
                print("Settings removed from applications_db.json")
                return True
            
            return True
            
        except Exception as e:
            print(f"Error removing settings from applications_db.json: {e}")
            return False


# Global config manager instance
config_manager = ConfigManager()

def get_config() -> Dict[str, Any]:
    """Get current configuration"""
    return config_manager.load_config()

def save_config(config: Dict[str, Any]) -> bool:
    """Save configuration"""
    return config_manager.save_config(config)

def get_setting(key: str, default: Any = None) -> Any:
    """Get a specific setting value"""
    return config_manager.get_setting(key, default)

def set_setting(key: str, value: Any) -> bool:
    """Set a specific setting value"""
    return config_manager.set_setting(key, value)
