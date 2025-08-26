# ImmoMate - Automated ImmoScout24 Application System

ImmoMate is a comprehensive Python automation tool that not only extracts rental property listings from your saved searches on ImmoScout24.de but also automatically applies to them with intelligent field detection and Telegram notifications.

## Features

### 🏠 Core Functionality
- Extracts rental property details from ImmoScout24 saved searches
- Collects price, address, title, room count, and square meters for each listing
- 👤 Extracts contact person names (filters for personal contacts: "Herr"/"Frau")
- 🔍 Supports multiple saved searches with proper naming
- 📄 Handles pagination automatically to capture all available listings
- 🚫 Removes duplicate listings found across multiple searches
- 📝 Provides detailed summary with clear categorization by saved search

### 🤖 Automated Application System
- **Application Form Analysis** - Discovers and analyzes application forms:
  - Opens "Nachricht" buttons on listing pages
  - Analyzes form fields, dropdowns, checkboxes, text areas
  - Identifies pre-filled and required fields
  - Automatically fills forms with your pre-configured data
- **Intelligent Field Detection** - Detects ALL fields (mandatory + optional)
- **Auto-Application** - Automatically applies to new listings in test/live mode
- **Field Database Management** - Learns and improves field coverage over time

### 📱 Telegram Bot Integration
- **🔔 Real-time Notifications** for all important events:
  - Missing field alerts with detailed field information
  - New application notifications (success/failure status)
  - System error notifications for troubleshooting
- **🧠 Intelligent Field Management**:
  - Automatic field addition to database with smart suggestions
  - Field value suggestions based on field names and types
  - Continuous learning and database improvement
- **⚙️ Easy Setup and Management** through interactive menu system

### 🎯 Advanced Features
- **Fast Mode** - Optimized for quick scanning and processing
- **Auto-Start Mode** - Hands-free continuous monitoring
- **Test Mode** - Safe testing without actual applications
- **Field Database Management** - Complete control over field data
- **Error Handling** - Comprehensive error reporting and recovery
- **🌐 Web Interface** - Modern dashboard for monitoring and configuration

### 🌐 Web Interface Features
- **📊 Real-time Dashboard** - Live monitoring with statistics and logs
- **⚙️ Configuration Management** - Easy settings adjustment through web UI
- **📝 Application Tracking** - View all applied listings with clickable archive links
- **🗂️ Archived Listings Browser** - Open saved listing pages directly from the web interface
- **💬 Telegram Chat View** - See bot messages in real-time
- **🎛️ System Controls** - Start/stop monitoring from the web interface
- **📱 Responsive Design** - Works on desktop, tablet, and mobile devices

## Prerequisites

### Software Requirements

- **Python 3.7+** with pip
- **Google Chrome browser**
- **ChromeDriver** (included in the project)
- **Telegram account** (for notifications)

### Python Dependencies

The script requires Selenium WebDriver and Requests. Install them using:

```bash
pip install selenium>=4.0.0 requests
```

For the web interface, install additional dependencies:

```bash
pip install -r requirements_web.txt
```

Or use the provided setup scripts:

```bash
setup.bat          # Console dependencies
setup_web.bat      # Web interface dependencies
```

## 🌐 Web Interface Setup

ImmoMate includes a modern web-based dashboard for monitoring and configuration.

### Quick Start

1. **Install web dependencies**:
   ```bash
   setup_web.bat
   ```

2. **Start the web interface**:
   ```bash
   python web_interface.py
   ```

3. **Open your browser** and go to `http://localhost:5000`

### Web Interface Features

- **📊 Real-time Dashboard**: Monitor system status, logs, and statistics in real-time
- **⚙️ Configuration Panel**: Modify all settings through an intuitive web UI
- **📝 Application History**: View all applied listings with clickable links to open archived pages
- **🗂️ Archived Listings Browser**: Browse and open saved listing HTML files directly in your browser
- **💬 Telegram Monitor**: See Telegram bot messages in a chat-like interface
- **🎛️ System Controls**: Start/stop monitoring, test Telegram, and more
- **📱 Mobile-Friendly**: Responsive design works on all devices

### Dashboard Overview

The dashboard provides several key areas:

1. **System Status**: Shows whether monitoring is active and current statistics
2. **Control Panel**: Start/stop monitoring, test Telegram, refresh data
3. **System Logs**: Real-time log display with color-coded severity levels
4. **Telegram Chat**: View bot messages and their status in real-time
5. **Application History**: List of all submitted applications with "View" buttons to open archived listings
6. **Archived Listings**: Recent saved listing pages that can be opened directly in new tabs
7. **Statistics**: Scan counts, timing information, and system uptime

### Configuration Management

The web interface allows you to configure:

- **General Settings**: Test mode, auto-apply, fast mode, check intervals
- **Telegram Settings**: Bot configuration, notification preferences
- **Field Management**: Auto-add fields, database management
- **Application Templates**: Customize application messages and data

## 📱 Telegram Bot Setup

The Telegram bot integration provides real-time notifications for all important events during the automation process. Here's how to set it up:

### Step 1: Create a Telegram Bot

1. **Open Telegram** and search for `@BotFather`
2. **Start a chat** with BotFather and send `/newbot`
3. **Choose a name** for your bot (e.g., "ImmoMate Notifications")
4. **Choose a username** for your bot (must end with 'bot', e.g., "immomate_notifications_bot")
5. **Save the bot token** - BotFather will provide a token like `123456789:ABCdefGHIjklMNOpqrsTUVwxyz`

### Step 2: Get Your Chat ID

1. **Send a message** to your newly created bot (any message will do)
2. **Run ImmoMate** and select option 5 "🤖 Setup Telegram notifications"
3. **Enter your bot token** when prompted
4. **The system will automatically detect your chat ID** from the message you sent

### Step 3: Configure ImmoMate

The setup process will automatically update your `applications_db.json` file with:

```json
{
  "settings": {
    "telegram": {
      "enabled": true,
      "bot_token": "YOUR_BOT_TOKEN_HERE",
      "chat_id": "YOUR_CHAT_ID_HERE",
      "notify_missing_fields": true,
      "notify_new_applications": true,
      "notify_errors": true
    }
  }
}
```

### Step 4: Test the Setup

After configuration, the system will send a test message to verify the connection. You should receive:

```
🎉 ImmoMate Telegram Bot Setup Complete!

Your bot is now configured and ready to send notifications.
You will receive alerts for:
• Missing form fields
• New applications (success/failure)
• System errors

Test message sent successfully! ✅
```

## 📱 Telegram Notification Types

### 🔍 Missing Fields Notifications

When ImmoMate discovers form fields that aren't in your database, you'll receive detailed notifications like:

```
⚠️ MISSING FIELDS DETECTED

🏠 Listing: Beautiful 2-room apartment in Berlin
🆔 ID: 123456789
📍 Fields missing from database:

📝 Input Fields:
• vonplz (Start-PLZ) - optional
• previous_address (Previous Address) - required

📋 Dropdown Fields:
• move_in_date (Move-in Date) - required
  Options: immediate, flexible, specific_date

☑️ Checkbox Fields:
• newsletter_consent (Newsletter) - optional

💡 These fields will be auto-added to your database with suggested values if auto_add_fields is enabled.
```

### ✅ Application Notifications

Get instant feedback on your applications:

**Success Notification:**
```
✅ APPLICATION SUCCESSFUL

🏠 Listing: Beautiful 2-room apartment in Berlin
🆔 ID: 123456789
📊 Status: Successfully submitted
🧪 Mode: Test Mode
⏰ Applied: 2025-08-01 10:30:15

Your application has been submitted successfully! 🎉
```

**Failure Notification:**
```
❌ APPLICATION FAILED

🏠 Listing: Beautiful 2-room apartment in Berlin
🆔 ID: 123456789
📊 Status: Submission failed
💥 Error: Form validation error
⏰ Attempted: 2025-08-01 10:30:15

Please check the application manually. 🔍
```

### 🚨 Error Notifications

System errors are reported immediately:

```
🚨 IMMOMATE ERROR ALERT

📍 Location: Main Application
🕐 Time: 2025-08-01 10:30:15
💥 Error: Connection timeout

Details: Unable to connect to ImmoScout24. Please check your internet connection.

The system will retry automatically. 🔄
```

## 🛠️ Advanced Telegram Configuration

### Notification Preferences

You can customize which notifications to receive by editing `applications_db.json`:

```json
{
  "settings": {
    "telegram": {
      "enabled": true,
      "bot_token": "YOUR_TOKEN",
      "chat_id": "YOUR_CHAT_ID",
      "notify_missing_fields": true,    // Missing field alerts
      "notify_new_applications": true,  // Application success/failure
      "notify_errors": true            // System error alerts
    }
  }
}
```

### Auto-Add Fields Setting

Control whether missing fields are automatically added to your database:

```json
{
  "settings": {
    "auto_add_fields": true  // Automatically add missing fields with suggestions
  }
}
```

When `auto_add_fields` is enabled:
- Missing fields are automatically added to your database
- Smart value suggestions are provided based on field names
- You only get notified about fields that still need manual values
- The system learns and improves over time

### Managing Your Telegram Bot

Use menu option 6 "📝 Manage field database" to:
- View notification statistics
- Toggle auto-add fields setting
- Test Telegram connectivity
- Update notification preferences

## Setup Instructions

### 1. Chrome Setup

1. **Close all Chrome windows**
2. **Run the script** - It will automatically start Chrome with remote debugging
3. **Login to ImmoScout24** when prompted
4. **Create saved searches** for the properties you want to monitor

### 2. Configuration

1. **Edit applications_db.json** to set your preferences:
   - `test_mode`: Set to `false` for live applications
   - `auto_apply`: Set to `true` for automatic applications
   - `check_interval_minutes`: How often to check for new listings
   - `auto_start`: Set to `true` to start monitoring immediately

2. **Configure your personal data** in the `general_form_fields` section

3. **Setup Telegram notifications** (optional but recommended)

### 3. Running the Application

**Option A: Console Interface (Traditional)**
```bash
python immo_mate.py
```

**Option B: Web Interface (Recommended)**
```bash
python web_interface.py
```
Then open `http://localhost:5000` in your browser.

**Option C: Launcher Script**
```bash
start_immomate.bat
```
Choose between console or web interface.

Choose from the interactive menu:
1. 🔄 Start continuous monitoring (recommended)
2. 🔍 Single scan for new listings
3. 📊 View applied listings only
4. ⚙️ Change settings
5. 🤖 Setup Telegram notifications
6. 📝 Manage field database

## Configuration File Structure

ImmoMate now uses a dedicated `config.json` file for all system settings, separate from the applications database. This provides better organization and prevents accidental data loss.

### config.json

```json
{
  "settings": {
    "auto_add_fields": true,
    "auto_apply": true,
    "auto_start": true,
    "check_interval_minutes": 2,
    "download_listings": true,
    "fast_mode": true,
    "telegram": {
      "bot_token": "YOUR_BOT_TOKEN",
      "chat_id": "YOUR_CHAT_ID",
      "enabled": true,
      "notify_errors": true,
      "notify_missing_fields": true,
      "notify_new_applications": true
    },
    "test_mode": true
  }
}
```

### applications_db.json (Legacy)

If you have an existing `applications_db.json` with settings, ImmoMate will automatically migrate them to `config.json` on first run. You can also run the migration manually:

```bash
python migrate_config.py
```

The `applications_db.json` file now only contains:
- Applied listings data
- General form fields
- Field database information

### Configuration Options

| Setting | Description | Default |
|---------|-------------|---------|
| `test_mode` | When enabled, applications aren't actually submitted | `true` |
| `auto_apply` | Automatically apply to new listings | `true` |
| `auto_start` | Start monitoring automatically on launch | `true` |
| `fast_mode` | Optimized processing with minimal logging | `true` |
| `download_listings` | Save HTML copies of listings | `true` |
| `auto_add_fields` | Automatically add discovered fields | `true` |
| `check_interval_minutes` | Minutes between listing checks | `2` |

### Telegram Configuration

| Setting | Description | Default |
|---------|-------------|---------|
| `enabled` | Enable Telegram notifications | `false` |
| `bot_token` | Bot token from @BotFather | `""` |
| `chat_id` | Your Telegram chat ID | `""` |
| `notify_missing_fields` | Notify about missing form fields | `true` |
| `notify_new_applications` | Notify about new applications | `true` |
| `notify_errors` | Notify about system errors | `true` |

## Troubleshooting

### Common Issues

#### Telegram Bot Not Working
- **Check bot token**: Make sure the token is correct and active
- **Verify chat ID**: Send a new message to your bot and reconfigure
- **Test connection**: Use menu option 5 to test the setup
- **Check internet**: Ensure you have internet connectivity

#### Missing Field Notifications Too Frequent
- **Enable auto-add fields**: Set `"auto_add_fields": true` in settings
- **Disable missing field notifications**: Set `"notify_missing_fields": false`
- **Use field management**: Menu option 6 to manually add common fields

#### Chrome Connection Issues
- **Solution**: Close all Chrome windows and restart the script
- **Cause**: Chrome may already be running without remote debugging

#### Script hangs during Chrome startup
- **Solution**: Close all Chrome windows and restart the script
- **Cause**: Chrome may already be running without remote debugging

### Debug Mode

The script provides detailed logging. If you encounter issues, check the console output for:
- Number of saved searches found
- Number of listings per search
- Any error messages during extraction
- Telegram notification status

## Technical Details

### How It Works

1. **🚀 Automatic Chrome Startup**: Detects if Chrome is running with remote debugging, starts it if needed
2. **🔐 Login Detection**: Checks for login status by looking for specific elements on the dashboard
3. **🚪 Interactive Login**: Guides users through manual login when needed
4. **📡 Remote Debugging Connection**: Connects to Chrome via localhost:9222
5. **🎯 Element Detection**: Uses multiple XPath selectors to find listings
6. **📊 Data Extraction**: Extracts data directly from listing cards without opening individual pages
7. **📄 Pagination Handling**: Automatically navigates through multiple pages
8. **🚫 Duplicate Prevention**: Uses listing IDs (obid) to identify and remove duplicates
9. **🤖 Form Analysis**: Analyzes application forms to detect all field types
10. **📱 Real-time Notifications**: Sends Telegram alerts for all important events

### Intelligent Field Management

The system employs several intelligent strategies:

1. **Smart Field Detection**: Recognizes all form elements (inputs, selects, textareas, checkboxes)
2. **Value Suggestions**: Suggests appropriate values based on field names and types
3. **Auto-Learning**: Automatically adds missing fields to improve coverage
4. **Context Awareness**: Uses existing user data to suggest similar field values
5. **Type-Specific Defaults**: Provides appropriate defaults for different field types

### Telegram Integration Architecture

- **Webhook-free**: Uses simple HTTP requests to Telegram Bot API
- **Error Resilient**: Continues operation even if Telegram is unavailable
- **Rate Limited**: Respects Telegram's API limits
- **Secure**: Bot token stored locally, no data transmitted externally

### Customization

You can modify the script to:
- Change the remote debugging port (default: 9222)
- Adjust wait times for slower connections
- Add additional data fields to extract
- Modify the notification message formats
- Add custom field suggestion rules
- Integrate with other notification systems

## Security Notes

- The script only reads data from ImmoScout24; it doesn't modify anything harmful
- Your login credentials are handled by Chrome, not by the script
- Session data is stored locally in the `chrome-profile` directory
- Telegram bot token is stored locally in `applications_db.json`
- No personal data is transmitted outside your local machine
- All Telegram communication uses HTTPS encryption

## Support

If you encounter issues:

1. **🚀 Check Chrome startup**: The script should automatically start Chrome
2. **🔐 Check login status**: The script will guide you through login if needed
3. **📋 Ensure saved searches exist**: Create saved searches on ImmoScout24 first
4. **📝 Check console output**: Look for detailed error messages and status updates
5. **📱 Test Telegram**: Use menu option 5 to verify bot configuration
6. **🛠️ Use field management**: Menu option 6 to manage field database

## Best Practices

### For Optimal Performance
- Use **fast mode** for quicker scanning
- Enable **auto-add fields** for hands-free operation
- Set appropriate **check intervals** (2-5 minutes recommended)
- Keep your **field database updated** with common fields

### For Telegram Notifications
- Create a **dedicated bot** for ImmoMate notifications
- Use a **private chat** (don't add the bot to groups)
- Enable all notification types initially, then customize as needed
- Keep your **bot token secure** and don't share it

### For Field Management
- Regularly review **auto-added fields** for accuracy
- Use **descriptive values** for better form filling
- Keep **personal information updated** in the database
- Use the **field management menu** to maintain data quality

## License

This tool is for personal use only. Please respect ImmoScout24's terms of service and use responsibly. The Telegram Bot API usage complies with Telegram's Terms of Service.
