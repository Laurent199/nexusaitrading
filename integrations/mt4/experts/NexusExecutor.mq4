//+------------------------------------------------------------------+
//| NexusExecutor.mq4 — NEXUS Trading Signals execution adapter      |
//+------------------------------------------------------------------+
#property copyright "NEXUS Trading Signals"
#property version   "1.0.0"
#property strict

input string InpGatewayURL   = "https://api.nexustradingsignals.com";
input string InpBridgeToken  = "";
input int    InpPollSeconds  = 5;
input bool   InpDryRun       = true;
input string InpSymbolPrefix = "";
input string InpSymbolSuffix = "";

string gatewayUrl;

int OnInit()
{
   gatewayUrl = InpGatewayURL;
   while(StringLen(gatewayUrl) > 0 && StringSubstr(gatewayUrl, StringLen(gatewayUrl)-1, 1) == "/")
      gatewayUrl = StringSubstr(gatewayUrl, 0, StringLen(gatewayUrl)-1);
   if(InpBridgeToken == "")
      Print("NexusExecutor: InpBridgeToken is required");
   EventSetTimer(InpPollSeconds);
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
}

void OnTimer()
{
   SendHeartbeat();
   PollCommands();
}

void SendHeartbeat()
{
   string body = "{\"login\":" + IntegerToString(AccountLogin())
      + ",\"server\":\"" + JsonEscape(AccountServer())
      + "\",\"name\":\"" + JsonEscape(AccountName())
      + "\",\"balance\":" + DoubleToString(AccountBalance(), 2)
      + ",\"equity\":" + DoubleToString(AccountEquity(), 2)
      + ",\"margin_free\":" + DoubleToString(AccountFreeMargin(), 2)
      + ",\"currency\":\"" + JsonEscape(AccountCurrency())
      + "\",\"build\":0}";
   HttpPost("/api/v1/integrations/ea/heartbeat", body);
}

void PollCommands()
{
   if(InpBridgeToken == "")
      return;

   string body;
   string headers;
   string response;
   if(!HttpGet("/api/v1/integrations/ea/pending", response, headers))
      return;

   int searchFrom = 0;
   while(true)
   {
      int idPos = StringFind(response, "\"command_id\"", searchFrom);
      if(idPos < 0)
         break;
      int idValue = StringFind(response, "\"", idPos + 14);
      if(idValue < 0)
         break;
      int idEnd = StringFind(response, "\"", idValue + 1);
      if(idEnd < 0)
         break;
      string commandId = StringSubstr(response, idValue + 1, idEnd - idValue - 1);

      int nextId = StringFind(response, "\"command_id\"", idEnd + 1);
      int blockEnd = (nextId < 0 ? StringLen(response) : nextId);
      string block = StringSubstr(response, idPos, blockEnd - idPos);

      string kind = JsonStringValue(block, "kind");
      if(kind == "open")
         ExecuteOpen(commandId, block);
      else if(kind == "close")
         ExecuteClose(commandId, block);

      searchFrom = idEnd + 1;
   }
}

void ExecuteOpen(string commandId, string block)
{
   string symbol = BrokerSymbol(JsonStringValue(block, "symbol"));
   string side = JsonStringValue(block, "side");
   double volume = JsonDoubleValue(block, "volume");
   double sl = JsonDoubleValue(block, "sl");
   double tp = JsonDoubleValue(block, "tp");

   if(symbol == "" || volume <= 0.0)
   {
      ReportResult(commandId, false, 0, 0.0, "invalid open command");
      return;
   }

   if(InpDryRun)
   {
      Print("NexusExecutor DRY-RUN open: ", symbol, " ", side, " ", DoubleToString(volume, 2));
      ReportResult(commandId, true, 0, MarketInfo(symbol, MODE_BID), "dry-run");
      return;
   }

   int type = (side == "BUY") ? OP_BUY : ((side == "SELL") ? OP_SELL : -1);
   if(type < 0)
   {
      ReportResult(commandId, false, 0, 0.0, "invalid side");
      return;
   }

   RefreshRates();
   double price = (type == OP_BUY) ? Ask : Bid;
   int ticket = OrderSend(symbol, type, volume, price, 20, sl, tp,
                          "NEXUS", 424242, 0, clrNONE);
   if(ticket < 0)
   {
      ReportResult(commandId, false, 0, 0.0, "OrderSend failed: " + IntegerToString(GetLastError()));
      return;
   }

   if(!OrderSelect(ticket, SELECT_BY_TICKET, MODE_TRADES))
   {
      ReportResult(commandId, true, ticket, price, "ticket opened");
      return;
   }
   ReportResult(commandId, true, ticket, OrderOpenPrice(), "");
}

void ExecuteClose(string commandId, string block)
{
   int ticket = (int)JsonDoubleValue(block, "ticket");
   if(ticket <= 0)
   {
      ReportResult(commandId, false, 0, 0.0, "invalid close ticket");
      return;
   }

   if(InpDryRun)
   {
      Print("NexusExecutor DRY-RUN close ticket=", ticket);
      ReportResult(commandId, true, ticket, 0.0, "dry-run");
      return;
   }

   if(!OrderSelect(ticket, SELECT_BY_TICKET, MODE_TRADES))
   {
      ReportResult(commandId, false, ticket, 0.0, "ticket not found");
      return;
   }

   RefreshRates();
   double closePrice = (OrderType() == OP_BUY) ? Bid : Ask;
   bool ok = OrderClose(ticket, OrderLots(), closePrice, 20, clrNONE);
   if(!ok)
   {
      ReportResult(commandId, false, ticket, 0.0, "OrderClose failed: " + IntegerToString(GetLastError()));
      return;
   }
   ReportResult(commandId, true, ticket, closePrice, "");
}

string BrokerSymbol(string symbol)
{
   StringTrimLeft(symbol);
   StringTrimRight(symbol);
   StringReplace(symbol, "/", "");
   if(InpSymbolPrefix != "" && StringFind(symbol, InpSymbolPrefix) != 0)
      symbol = InpSymbolPrefix + symbol;
   if(InpSymbolSuffix != "" && StringFind(symbol, InpSymbolSuffix, StringLen(symbol)-StringLen(InpSymbolSuffix)) < 0)
      symbol = symbol + InpSymbolSuffix;
   return symbol;
}

void ReportResult(string commandId, bool ok, int ticket, double price, string error)
{
   string body = "{\"command_id\":\"" + JsonEscape(commandId)
      + "\",\"ok\":" + (ok ? "true" : "false")
      + "\",\"ticket\":" + (ticket > 0 ? IntegerToString(ticket) : "null")
      + ",\"price\":" + (price > 0.0 ? DoubleToString(price, 10) : "null")
      + ",\"error\":" + (error == "" ? "null" : "\"" + JsonEscape(error) + "\"") + "}";
   HttpPost("/api/v1/integrations/ea/result", body);
}

bool HttpGet(string path, string &response, string &headers)
{
   char data[];
   char result[];
   string resultHeaders;
   string requestHeaders = "Authorization: Bearer " + InpBridgeToken + "\r\n";
   int statusCode = WebRequest("GET", gatewayUrl + path, requestHeaders, "", 10000, data, 0, result, resultHeaders);
   if(statusCode < 0)
   {
      Print("NexusExecutor: WebRequest denied or failed: ", GetLastError(), " ", gatewayUrl + path);
      return false;
   }
   response = CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8);
   headers = resultHeaders;
   return statusCode >= 200 && statusCode < 300;
}

bool HttpPost(string path, string body)
{
   char data[];
   char result[];
   StringToCharArray(body, data, 0, StringLen(body), CP_UTF8);
   string resultHeaders;
   string requestHeaders = "Authorization: Bearer " + InpBridgeToken + "\r\nContent-Type: application/json\r\n";
   int statusCode = WebRequest("POST", gatewayUrl + path, requestHeaders, "", 10000,
                               data, ArraySize(data)-1, result, resultHeaders);
   if(statusCode < 0)
   {
      Print("NexusExecutor: POST WebRequest failed: ", GetLastError(), " ", gatewayUrl + path);
      return false;
   }
   return statusCode >= 200 && statusCode < 300;
}

string JsonEscape(string value)
{
   StringReplace(value, "\\", "\\\\");
   StringReplace(value, "\"", "\\\"");
   StringReplace(value, "\r", "\\r");
   StringReplace(value, "\n", "\\n");
   return value;
}

string JsonStringValue(string json, string key)
{
   string needle = "\"" + key + "\"";
   int pos = StringFind(json, needle);
   if(pos < 0)
      return "";
   int colon = StringFind(json, ":", pos);
   if(colon < 0)
      return "";
   int quote = StringFind(json, "\"", colon);
   if(quote < 0)
      return "";
   int end = StringFind(json, "\"", quote + 1);
   if(end < 0)
      return "";
   return StringSubstr(json, quote + 1, end - quote - 1);
}

double JsonDoubleValue(string json, string key)
{
   string needle = "\"" + key + "\"";
   int pos = StringFind(json, needle);
   if(pos < 0)
      return 0.0;
   int colon = StringFind(json, ":", pos);
   if(colon < 0)
      return 0.0;
   int start = colon + 1;
   while(start < StringLen(json) && (StringGetCharacter(json, start) == ' ' || StringGetCharacter(json, start) == '\r' || StringGetCharacter(json, start) == '\n'))
      start++;
   int end = start;
   while(end < StringLen(json))
   {
      ushort c = StringGetCharacter(json, end);
      if(c == ',' || c == '}' || c == ' ' || c == '\r' || c == '\n')
         break;
      end++;
   }
   return StringToDouble(StringSubstr(json, start, end-start));
}
