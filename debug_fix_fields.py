"""
Debug logging for Fix Fields and Retry workflow
This file will track all steps of the process to identify where errors occur
"""
import json
import os
from datetime import datetime

class FixFieldsDebugLogger:
    def __init__(self, log_file='logs/fix_fields_debug.log'):
        self.log_file = log_file
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        
    def log(self, message, level='INFO'):
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f"[{timestamp}] {level}: {message}\n"
        
        with open(self.log_file, 'a', encoding='utf-8') as f:
            f.write(log_entry)
        
        print(f"DEBUG: {message}")
    
    def log_database_state(self, obid):
        """Log the current state of both databases for debugging"""
        try:
            # Check failed applications database
            if os.path.exists('failed_applications_db.json'):
                with open('failed_applications_db.json', 'r', encoding='utf-8') as f:
                    failed_db = json.load(f)
                
                applications = failed_db.get('applications', {})
                self.log(f"Failed applications database contains {len(applications)} applications")
                
                if obid in applications:
                    app = applications[obid]
                    self.log(f"Application {obid} FOUND in failed database")
                    self.log(f"  - Failed date: {app.get('failed_date', 'N/A')}")
                    self.log(f"  - Reason: {app.get('failure_reason', 'N/A')}")
                    self.log(f"  - Retry requested: {app.get('retry_requested', False)}")
                    self.log(f"  - Retry status: {app.get('retry_status', 'None')}")
                else:
                    self.log(f"Application {obid} NOT FOUND in failed database")
                    self.log(f"Available applications: {list(applications.keys())}")
            else:
                self.log("Failed applications database does not exist")
            
            # Check pending updates
            if os.path.exists('pending_field_updates_db.json'):
                with open('pending_field_updates_db.json', 'r', encoding='utf-8') as f:
                    pending_updates = json.load(f)
                
                self.log(f"Pending updates database contains {len(pending_updates)} entries")
                
                if obid in pending_updates:
                    update_info = pending_updates[obid]
                    self.log(f"Pending update for {obid}: {update_info}")
                else:
                    self.log(f"No pending updates for {obid}")
                    
            else:
                self.log("Pending updates database does not exist")
                
        except Exception as e:
            self.log(f"Error checking database state: {e}", 'ERROR')

# Create global debug logger instance
debug_logger = FixFieldsDebugLogger()
