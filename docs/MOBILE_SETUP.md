# Mobile Trading Setup Guide

**How to use NEXUS auto-trading from your mobile phone.**

## Overview

The MT5 Agent must run on a Windows PC (where MetaTrader 5 is installed), but you can control everything from your mobile phone through the NEXUS web app.

## Architecture

```
┌─────────────────┐
│  Mobile Phone   │
│  (NEXUS Web App)│
└────────┬────────┘
         │ HTTPS
         ▼
┌─────────────────┐
│  NEXUS API      │
│  (Cloud)        │
└────────┬────────┘
         │ Cloudflare Tunnel
         ▼
┌─────────────────┐
│  MT5 Agent      │
│  (Windows PC)   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  MetaTrader 5   │
│  Terminal       │
└─────────────────┘
```

## Option 1: Home PC Setup (Free)

### Setup (One-time, on your Windows PC)

1. **Download and run the MT5 Agent Launcher**
   - Go to NEXUS Trading page on your PC
   - Click "⬇ Download Launcher"
   - Extract and run `launcher.bat`
   - Enter your credentials
   - Click "Start Agent"

2. **Keep the agent running**
   - Leave the launcher window open
   - Your PC must stay on and connected to internet

### Use from Mobile

1. **Open NEXUS web app** on your phone's browser
   - Go to your NEXUS URL
   - Log in with your account

2. **What you can do on mobile:**
   - ✅ View account balance and equity
   - ✅ View open positions and floating P/L
   - ✅ View closed trades and performance metrics
   - ✅ Enable/disable auto-trading
   - ✅ Adjust risk settings (max risk, daily loss, etc.)
   - ✅ Set probability threshold
   - ✅ View AI signals and analysis
   - ✅ Place manual orders
   - ✅ Close positions
   - ✅ Use kill switch to stop all trading

3. **What you CANNOT do on mobile:**
   - ❌ Start/stop the MT5 Agent (must be done on PC)
   - ❌ Connect new MT5 accounts (must be done on PC)

### Limitations

- **PC must stay on**: If your PC turns off or loses internet, trading stops
- **Not truly 24/7**: You need to keep your PC running
- **Latency**: Commands go through the cloud to your PC

---

## Option 2: Cloud VPS Setup (Recommended for 24/7 Trading)

### Why Use a VPS?

- ✅ **24/7 uptime** - VPS runs even when your PC is off
- ✅ **Faster execution** - Low latency to broker servers
- ✅ **Mobile-friendly** - Control everything from your phone
- ✅ **Reliable** - No dependency on home internet/PC
- ✅ **Affordable** - Windows VPS ~$5-15/month

### VPS Providers

| Provider | Price | Windows | Notes |
|----------|-------|---------|-------|
| Contabo | ~$6-15/mo | Yes | Good value, Germany |
| DigitalOcean | ~$20/mo | Yes | Reliable, popular |
| AWS | ~$15-30/mo | Yes | Flexible, complex |
| Vultr | ~$16/mo | Yes | Good performance |
| Kamatera | ~$19/mo | Yes | Various locations |

### Step-by-Step VPS Setup

#### 1. Purchase and Set Up VPS

1. **Sign up** for a VPS provider (e.g., Contabo)
2. **Choose** a Windows VPS plan (minimum: 2 CPU, 4GB RAM)
3. **Select** a data center close to your broker's server
4. **Complete** purchase and wait for VPS to be ready
5. **Get** VPS credentials (IP, username, password)

#### 2. Connect to VPS

**Using Remote Desktop (Windows):**
1. Open Remote Desktop Connection (`mstsc.exe`)
2. Enter VPS IP address
3. Click Connect
4. Enter VPS username and password

**Using Android:**
1. Install "Microsoft Remote Desktop" app
2. Add PC with VPS IP
3. Connect with credentials

**Using iOS:**
1. Install "Microsoft Remote Desktop" app
2. Add PC with VPS IP
3. Connect with credentials

#### 3. Install MetaTrader 5 on VPS

1. **Download MT5** from MetaQuotes website on the VPS
2. **Install** MT5 in default location
3. **Open MT5** and log into your trading account
4. **Enable** algorithmic trading (Tools → Options → Expert Advisors)

#### 4. Install Python on VPS

1. **Download Python 3.10+** from python.org
2. **Install** with "Add to PATH" checked
3. **Verify** installation: Open Command Prompt and run `python --version`

#### 5. Download and Run MT5 Agent

1. **Download** the agent folder from GitHub (or transfer from your PC)
2. **Extract** to a folder on the VPS (e.g., `C:\MT5Agent`)
3. **Run** `launcher.bat`
4. **Enter** your NEXUS and MT5 credentials
5. **Click** "Start Agent"

#### 6. Configure for 24/7 Operation

**Option A: Keep RDP session open**
- Keep the Remote Desktop session connected
- Agent runs while session is active

**Option B: Run as Windows Service (Advanced)**
- Use NSSM (Non-Sucking Service Manager)
- Configure agent to run as background service
- Agent continues running even when RDP disconnected

#### 7. Test from Mobile

1. **Open NEXUS web app** on your phone
2. **Go to Trading page**
3. **Verify** account shows as "Connected"
4. **Test** by enabling auto-trading or placing a manual order

### VPS Maintenance

- **Monitor disk space** - MT5 stores history data
- **Check agent status** - Reconnect via RDP if needed
- **Update MT5** - When broker requires updates
- **Backup agent.json** - Save your credentials somewhere safe

---

## Mobile App Features

The NEXUS web app is mobile-responsive and supports:

### Dashboard
- Account balance and equity
- Open positions with floating P/L
- Recent trades and performance metrics
- Real-time price charts

### Trading
- Place manual market orders
- Close positions individually or all at once
- View order history
- Kill switch for emergency stop

### Auto-Trading
- Start/stop auto-trading engine
- Adjust probability threshold
- Configure risk settings (max risk, daily loss, max positions)
- View execution logs

### Signals
- View AI-generated signals
- Analyze market conditions
- Check win probabilities

### Settings
- Risk management settings
- Account management
- Connection status

---

## Troubleshooting

### Mobile shows "MT5 bridge unreachable"

**Cause:** Agent not running on PC/VPS

**Solution:**
1. Check if agent launcher is running on PC/VPS
2. Verify MT5 terminal is open and logged in
3. Check internet connection on PC/VPS
4. Restart the agent

### Can't connect to VPS via RDP

**Cause:** VPS offline or credentials wrong

**Solution:**
1. Check VPS is powered on (in provider dashboard)
2. Verify IP address is correct
3. Reset VPS password in provider dashboard
4. Try different RDP client

### Agent stopped after closing RDP

**Cause:** Windows session ended

**Solution:**
- Keep RDP session open (don't sign out)
- Or configure agent to run as Windows service (advanced)

### High latency on mobile orders

**Cause:** VPS location far from broker or mobile network slow

**Solution:**
- Choose VPS data center close to broker
- Use fast mobile connection (WiFi > 4G)
- Consider broker with API co-location

---

## Security Best Practices

### VPS Security
- Use strong password for VPS
- Enable Windows Firewall
- Keep Windows updated
- Don't share VPS credentials
- Use separate VPS for trading only

### Agent Security
- agent.json contains sensitive passwords
- Keep the agent folder private
- Don't commit agent.json to Git
- Back up agent.json securely
- Change passwords periodically

### Mobile Security
- Use screen lock on phone
- Don't save passwords in browser
- Log out after use if on shared device
- Use secure connection (HTTPS)

---

## Cost Comparison

| Setup | Cost | Uptime | Complexity |
|-------|------|--------|------------|
| Home PC | Free (electricity) | Variable | Low |
| Home PC + UPS | ~$100 one-time | Good | Medium |
| Cloud VPS | $5-15/month | Excellent | Medium |
| Dedicated Server | $50-100/month | Excellent | High |

**Recommendation:** Start with home PC, upgrade to VPS for serious 24/7 trading.

---

## Quick Start Summary

### For Home PC Users:
1. Run MT5 Agent Launcher on PC
2. Keep it running
3. Use mobile web app to control trading

### For VPS Users:
1. Rent Windows VPS
2. Install MT5 and Agent
3. Keep agent running 24/7
4. Use mobile web app to control trading

---

## Need Help?

- Check the main README for detailed agent setup
- Review LAUNCHER_README.md for launcher usage
- Contact support if VPS setup is too complex
