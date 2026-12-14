"""NEXUS MT5 Agent Launcher - Simple GUI for non-programmers.

A user-friendly desktop application to start/stop the MT5 Agent
without needing to use the command line.
"""

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from pathlib import Path


class AgentLauncher:
    def __init__(self, root):
        self.root = root
        self.root.title("NEXUS MT5 Agent Launcher")
        self.root.geometry("600x700")
        self.root.resizable(False, False)

        self.agent_process = None
        self.agent_thread = None
        self.running = False

        # Configuration file path
        self.config_file = Path(__file__).parent / "agent.json"

        # Load existing config if exists
        self.config = self.load_config()

        self.create_widgets()

    def load_config(self):
        """Load existing agent.json configuration."""
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r') as f:
                    return json.load(f)
            except Exception:
                pass
        # Return default template
        return {
            "nexus_api": "https://api.nexusautotrading.online/api/v1",
            "nexus_email": "",
            "nexus_password": "",
            "mt5_login": "",
            "mt5_password": "",
            "mt5_server": "MetaQuotes-Demo",
            "mt5_path": r"C:\Program Files\MetaTrader 5\terminal64.exe",
            "local_port": 18765,
            "environment": "demo",
            "bridge_token": ""
        }

    def save_config(self):
        """Save configuration to agent.json."""
        try:
            self.config["nexus_email"] = self.nexus_email.get()
            self.config["nexus_password"] = self.nexus_password.get()
            self.config["mt5_login"] = self.mt5_login.get()
            self.config["mt5_password"] = self.mt5_password.get()
            self.config["mt5_server"] = self.mt5_server.get()
            self.config["mt5_path"] = self.mt5_path.get()
            self.config["environment"] = self.environment.get()

            with open(self.config_file, 'w') as f:
                json.dump(self.config, f, indent=2)

            messagebox.showinfo("Success", "Configuration saved successfully!")
            return True
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save configuration: {e}")
            return False

    def create_widgets(self):
        """Create all GUI widgets."""
        # Header
        header_frame = ttk.Frame(self.root, padding="10")
        header_frame.pack(fill=tk.X)

        title_label = ttk.Label(
            header_frame,
            text="NEXUS MT5 Agent Launcher",
            font=("Arial", 16, "bold")
        )
        title_label.pack()

        subtitle_label = ttk.Label(
            header_frame,
            text="Connect your MetaTrader 5 account to NEXUS",
            font=("Arial", 10)
        )
        subtitle_label.pack()

        # Configuration Frame
        config_frame = ttk.LabelFrame(self.root, text="Configuration", padding="10")
        config_frame.pack(fill=tk.X, padx=10, pady=5)

        # NEXUS Credentials
        nexus_frame = ttk.Frame(config_frame)
        nexus_frame.pack(fill=tk.X, pady=5)

        ttk.Label(nexus_frame, text="NEXUS Email:", font=("Arial", 9, "bold")).grid(row=0, column=0, sticky=tk.W, pady=2)
        self.nexus_email = ttk.Entry(nexus_frame, width=40)
        self.nexus_email.grid(row=0, column=1, sticky=tk.EW, pady=2)
        self.nexus_email.insert(0, self.config.get("nexus_email", ""))

        ttk.Label(nexus_frame, text="NEXUS Password:", font=("Arial", 9, "bold")).grid(row=1, column=0, sticky=tk.W, pady=2)
        self.nexus_password = ttk.Entry(nexus_frame, width=40, show="*")
        self.nexus_password.grid(row=1, column=1, sticky=tk.EW, pady=2)
        self.nexus_password.insert(0, self.config.get("nexus_password", ""))

        # MT5 Credentials
        mt5_frame = ttk.Frame(config_frame)
        mt5_frame.pack(fill=tk.X, pady=5)

        ttk.Label(mt5_frame, text="MT5 Account Number:", font=("Arial", 9, "bold")).grid(row=0, column=0, sticky=tk.W, pady=2)
        self.mt5_login = ttk.Entry(mt5_frame, width=40)
        self.mt5_login.grid(row=0, column=1, sticky=tk.EW, pady=2)
        self.mt5_login.insert(0, str(self.config.get("mt5_login", "")))

        ttk.Label(mt5_frame, text="MT5 Password:", font=("Arial", 9, "bold")).grid(row=1, column=0, sticky=tk.W, pady=2)
        self.mt5_password = ttk.Entry(mt5_frame, width=40, show="*")
        self.mt5_password.grid(row=1, column=1, sticky=tk.EW, pady=2)
        self.mt5_password.insert(0, self.config.get("mt5_password", ""))

        ttk.Label(mt5_frame, text="MT5 Server:", font=("Arial", 9, "bold")).grid(row=2, column=0, sticky=tk.W, pady=2)
        self.mt5_server = ttk.Entry(mt5_frame, width=40)
        self.mt5_server.grid(row=2, column=1, sticky=tk.EW, pady=2)
        self.mt5_server.insert(0, self.config.get("mt5_server", "MetaQuotes-Demo"))

        ttk.Label(mt5_frame, text="MT5 Path:", font=("Arial", 9, "bold")).grid(row=3, column=0, sticky=tk.W, pady=2)
        self.mt5_path = ttk.Entry(mt5_frame, width=40)
        self.mt5_path.grid(row=3, column=1, sticky=tk.EW, pady=2)
        self.mt5_path.insert(0, self.config.get("mt5_path", r"C:\Program Files\MetaTrader 5\terminal64.exe"))

        ttk.Label(mt5_frame, text="Environment:", font=("Arial", 9, "bold")).grid(row=4, column=0, sticky=tk.W, pady=2)
        self.environment = ttk.Combobox(mt5_frame, values=["demo", "live"], width=37)
        self.environment.grid(row=4, column=1, sticky=tk.EW, pady=2)
        self.environment.set(self.config.get("environment", "demo"))

        # Configure grid weights
        mt5_frame.columnconfigure(1, weight=1)

        # Save Button
        save_btn = ttk.Button(config_frame, text="Save Configuration", command=self.save_config)
        save_btn.pack(pady=10)

        # Instructions
        info_frame = ttk.LabelFrame(self.root, text="Before Starting", padding="10")
        info_frame.pack(fill=tk.X, padx=10, pady=5)

        instructions = """1. Make sure MetaTrader 5 is installed and running
2. Log into your MT5 account with the MASTER password (not investor)
3. Enable 'Allow algorithmic trading' in MT5 (Tools → Options → Expert Advisors)
4. Fill in your credentials above and click 'Save Configuration'
5. Click 'Start Agent' to connect"""

        ttk.Label(info_frame, text=instructions, justify=tk.LEFT).pack()

        # Control Buttons
        control_frame = ttk.Frame(self.root, padding="10")
        control_frame.pack(fill=tk.X)

        self.start_btn = ttk.Button(
            control_frame,
            text="▶ Start Agent",
            command=self.start_agent,
            width=20
        )
        self.start_btn.pack(side=tk.LEFT, padx=5)

        self.stop_btn = ttk.Button(
            control_frame,
            text="⏹ Stop Agent",
            command=self.stop_agent,
            width=20,
            state=tk.DISABLED
        )
        self.stop_btn.pack(side=tk.LEFT, padx=5)

        # Status
        self.status_label = ttk.Label(
            control_frame,
            text="Status: Stopped",
            font=("Arial", 10, "bold"),
            foreground="red"
        )
        self.status_label.pack(side=tk.RIGHT, padx=5)

        # Log Output
        log_frame = ttk.LabelFrame(self.root, text="Agent Log", padding="10")
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=10, state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True)

    def log(self, message):
        """Add message to log window."""
        self.log_text.config(state=tk.NORMAL)
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def start_agent(self):
        """Start the MT5 agent."""
        if self.running:
            messagebox.showwarning("Warning", "Agent is already running!")
            return

        # Save config first
        if not self.save_config():
            return

        self.running = True
        self.start_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.status_label.config(text="Status: Starting...", foreground="orange")
        self.log("Starting MT5 Agent...")

        # Start agent in a separate thread
        self.agent_thread = threading.Thread(target=self.run_agent, daemon=True)
        self.agent_thread.start()

    def stop_agent(self):
        """Stop the MT5 agent."""
        if not self.running:
            return

        self.log("Stopping agent...")
        if self.agent_process:
            self.agent_process.terminate()
            self.agent_process = None

        self.running = False
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)
        self.status_label.config(text="Status: Stopped", foreground="red")
        self.log("Agent stopped.")

    def run_agent(self):
        """Run the agent process and capture output."""
        try:
            # Start the agent process
            self.agent_process = subprocess.Popen(
                [sys.executable, "agent.py"],
                cwd=Path(__file__).parent,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True
            )

            self.status_label.config(text="Status: Running", foreground="green")
            self.log("Agent process started. Monitoring output...")

            # Read output line by line
            for line in self.agent_process.stdout:
                self.root.after(0, lambda l=line: self.log(l))

                # Check for success message
                if "Trading is live" in line:
                    self.root.after(0, lambda: self.status_label.config(text="Status: Connected ✓", foreground="green"))
                    self.root.after(0, lambda: self.log("✓ Agent successfully connected to NEXUS!"))

            # Process ended
            self.agent_process.wait()
            self.root.after(0, self.on_agent_stopped)

        except Exception as e:
            self.root.after(0, lambda: self.log(f"Error: {e}"))
            self.root.after(0, self.on_agent_stopped)

    def on_agent_stopped(self):
        """Handle agent stopped event."""
        self.running = False
        self.agent_process = None
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)
        self.status_label.config(text="Status: Stopped", foreground="red")
        self.log("Agent process ended.")


def main():
    root = tk.Tk()
    app = AgentLauncher(root)
    root.mainloop()


if __name__ == "__main__":
    main()
