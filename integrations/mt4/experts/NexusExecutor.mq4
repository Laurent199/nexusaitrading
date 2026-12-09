//+------------------------------------------------------------------+
//| NexusExecutor.mq4 — NEXUS Trading Signals execution adapter      |
//|                                                                  |
//| MT4 variant of the execution adapter. Roadmap item after MT5 is  |
//| validated on demo accounts.                                      |
//+------------------------------------------------------------------+
#property copyright "NEXUS Trading Signals"
#property version   "0.1.0"
#property strict

input string InpGatewayURL   = "https://api.nexustradingsignals.com";
input string InpBridgeToken  = "";
input int    InpPollSeconds  = 5;
input bool   InpDryRun       = true;

int OnInit()
{
   EventSetTimer(InpPollSeconds);
   Print("NexusExecutor (MT4) initialized. DryRun=", InpDryRun);
   return INIT_SUCCEEDED;
}

void OnTimer()
{
   // TODO(Sprint 5+): same flow as the MT5 expert, using OrderSend()
   // with broker-specific symbol mapping.
}

void OnDeinit(const const int reason)
{
   EventKillTimer();
}
