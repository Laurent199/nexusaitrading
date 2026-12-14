# NEXUS MT5 Agent Launcher

**Easy-to-use desktop application for non-programmers to connect their MT5 account to NEXUS.**

## 📱 Mobile Trading Support

**Important:** The MT5 Agent must run on a Windows PC (where MetaTrader 5 is installed), but you can control everything from your mobile phone!

- Run the agent on your PC or VPS
- Use the NEXUS mobile web app to control trading
- View account balance, positions, and P/L from anywhere
- Enable/disable auto-trading from your phone
- Place manual orders from mobile

📖 **For detailed mobile setup instructions, see:** [Mobile Setup Guide](https://github.com/Laurent199/nexusaitrading/blob/main/docs/MOBILE_SETUP.md)

## How to Use

### Step 1: Download the Launcher
1. Go to the Trading page in NEXUS
2. Click "⬇ Download MT5 Agent Launcher"
3. Extract the downloaded ZIP file

### Step 2: Prepare MetaTrader 5
1. Open MetaTrader 5 on your PC
2. Log into your trading account (use the **MASTER password**, not investor password)
3. Enable algorithmic trading:
   - Go to **Tools → Options**
   - Click **Expert Advisors** tab
   - Check **"Allow algorithmic trading"**
   - Click OK

### Step 3: Launch the Agent
1. Double-click `launcher.bat` (or `agent_launcher.py` if you have Python installed)
2. A window will open asking for your credentials
3. Fill in:
   - **NEXUS Email:** Your NEXUS account email
   - **NEXUS Password:** Your NEXUS account password
   - **MT5 Account Number:** Your MT5 login number
   - **MT5 Password:** Your MT5 master/trade password
   - **MT5 Server:** Your broker server name (e.g., "MetaQuotes-Demo")
4. Click **"Save Configuration"**
5. Click **"▶ Start Agent"**

### Step 4: Verify Connection
- Wait for the log to show: **"Trading is live"**
- The status will change to **"Connected ✓"**
- Refresh your NEXUS Trading page - you should see your account connected!

### Step 5: Keep it Running
- **Keep the launcher window open** while you want to trade
- When you're done, click **"⏹ Stop Agent"** or close the window

## Troubleshooting

### "MT5 initialize failed"
- Make sure MetaTrader 5 is open and logged in
- Check you're using the MASTER password (not investor password)
- Verify the MT5 path is correct (default: `C:\Program Files\MetaTrader 5\terminal64.exe`)

### "Authenticating with NEXUS... failed"
- Check your NEXUS email and password are correct
- Make sure you have an active NEXUS account

### "Agent process ended" immediately
- Check the log output for specific error messages
- Ensure Python 3.10+ is installed
- Try running as Administrator

## What the Launcher Does

The launcher automatically:
1. Saves your credentials locally (never sent to NEXUS servers)
2. Starts the MT5 bridge service
3. Creates a secure tunnel to NEXUS
4. Registers your account
5. Monitors the connection and auto-reconnects if needed

## Security

- Your MT5 password stays on your PC in `agent.json`
- The file is never uploaded or shared
- Keep the launcher folder private
- Don't share your `agent.json` file

## Requirements

- Windows PC
- MetaTrader 5 installed
- Python 3.10+ (included with the launcher package)
- Active NEXUS account
