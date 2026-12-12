#property strict
#property version   "1.1.0"
#property description "ELIA QUANT MT4 EA: executes only authenticated ACTIVE ELIA signals."

input string ELIA_API_BASE = "https://YOUR-ELIA-QUANT-HOST";
input string ELIA_API_TOKEN = "";
input int PollSeconds = 3;
input int SlippagePoints = 20;
input int MaxSpreadPoints = 35;
input int MagicNumber = 26121201;
input bool EnableAutoTrading = false;
input bool EnableScalp = true;
input bool EnableSwing = true;
input bool EnableMultiDay = true;
input bool UseRiskPercent = true;
input double RiskPercentScalp = 0.25;
input double RiskPercentSwing = 0.25;
input double RiskPercentMultiDay = 0.25;
input double FixedLots = 0.01;
input double ReferenceCapital = 10000.0;
input double TotalProfitTargetPercent = 20.0;
input double TotalMaxLossPercent = 15.0;
input double DailyProfitStopPercent = 0.0;
input double DailyLossStopPercent = 0.0;
input double WeeklyProfitStopPercent = 0.0;
input double WeeklyLossStopPercent = 0.0;
input int MaxOpenPositions = 3;
input double MaxEntryDeviationScalpPips = 5.0;
input double MaxEntryDeviationSwingPips = 20.0;
input double MaxEntryDeviationMultiDayPips = 40.0;
input bool EnableBreakEven = true;
input double BreakEvenAtR = 1.0;
input bool EnableTrailing = true;
input double TrailAtR = 1.5;
input double TrailDistanceR = 0.75;
input bool AllowLiveAccount = false;
input bool AllowDemoAccount = true;
input bool RequireExactAccount = true;
input int ExpectedAccountNumber = 0;
input string ExpectedServer = "";

string g_lastSignalId = "";
double g_dayStartEquity = 0.0;
double g_weekStartEquity = 0.0;
int g_dayOfYear = -1;
int g_weekOfYear = -1;

string Trim(string s) { StringTrimLeft(s); StringTrimRight(s); return s; }

string JsonValue(string json, string key) {
   string needle = "\"" + key + "\"";
   int p = StringFind(json, needle);
   if(p < 0) return "";
   p = StringFind(json, ":", p);
   if(p < 0) return "";
   p++;
   while(p < StringLen(json) && (StringGetCharacter(json,p)==' ' || StringGetCharacter(json,p)=='\"')) p++;
   int e = p;
   while(e < StringLen(json) && StringGetCharacter(json,e)!=',' &&
         StringGetCharacter(json,e)!='}' && StringGetCharacter(json,e)!='\"') e++;
   return Trim(StringSubstr(json,p,e-p));
}

double JNum(string json, string key) { return StrToDouble(JsonValue(json,key)); }

string Url(string path) {
   string base = ELIA_API_BASE;
   while(StringLen(base)>0 && StringSubstr(base,StringLen(base)-1,1)=="/")
      base = StringSubstr(base,0,StringLen(base)-1);
   return base + path;
}

bool Http(string method, string path, string body, string &out) {
   if(StringLen(ELIA_API_TOKEN)<24 || StringFind(ELIA_API_BASE,"https://")!=0) {
      Print("ELIA: configure HTTPS URL and API token.");
      return false;
   }
   char data[], result[];
   if(StringLen(body)>0) StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   else ArrayResize(data,0);
   string headers = "Content-Type: application/json\r\nAuthorization: Bearer " + ELIA_API_TOKEN + "\r\n";
   string responseHeaders;
   ResetLastError();
   int code = WebRequest(method,Url(path),headers,8000,data,result,responseHeaders);
   if(code<200 || code>=300) {
      Print("ELIA HTTP error=",code," terminal=",GetLastError()," body=",CharArrayToString(result));
      return false;
   }
   out = CharArrayToString(result,0,-1,CP_UTF8);
   return true;
}

string BaseSymbol() {
   string s = Symbol();
   StringToUpper(s);
   return StringSubstr(s,0,6);
}

double PipSize() {
   return ((Digits==3 || Digits==5) ? Point*10.0 : Point);
}

int CountMine() {
   int count=0;
   for(int i=OrdersTotal()-1;i>=0;i--)
      if(OrderSelect(i,SELECT_BY_POS,MODE_TRADES) && OrderMagicNumber()==MagicNumber)
         count++;
   return count;
}

int FindSignalTicket(string id) {
   string tag="ELIA:"+StringSubstr(id,0,20);
   for(int pool=0;pool<2;pool++) {
      int total=(pool==0 ? OrdersTotal() : OrdersHistoryTotal());
      for(int i=total-1;i>=0;i--) {
         if(!OrderSelect(i,SELECT_BY_POS,(pool==0 ? MODE_TRADES : MODE_HISTORY))) continue;
         if(OrderMagicNumber()==MagicNumber && StringFind(OrderComment(),tag)==0)
            return OrderTicket();
      }
   }
   return -1;
}

bool ModeEnabled(string mode) {
   StringToLower(mode);
   if(mode=="scalp") return EnableScalp;
   if(mode=="swing") return EnableSwing;
   if(mode=="multiday" || mode=="multi_day" || mode=="multi-day") return EnableMultiDay;
   return false;
}

double LotsForRisk(double entry,double sl,string mode,double riskMultiplier) {
   double step=MarketInfo(Symbol(),MODE_LOTSTEP);
   double minLot=MarketInfo(Symbol(),MODE_MINLOT);
   double maxLot=MarketInfo(Symbol(),MODE_MAXLOT);
   if(step<=0 || minLot<=0 || maxLot<minLot) return 0;
   int lotDigits=(step>=1.0?0:step>=0.1?1:step>=0.01?2:3);
   riskMultiplier=MathMax(0.1,MathMin(1.0,riskMultiplier));
   if(!UseRiskPercent) {
      double adjustedFixed=FixedLots*riskMultiplier;
      if(adjustedFixed<minLot) return 0;
      double fixed=MathMin(maxLot,MathFloor(adjustedFixed/step)*step);
      return NormalizeDouble(fixed,lotDigits);
   }
   StringToLower(mode);
   double riskPercent=(mode=="scalp"?RiskPercentScalp:mode=="swing"?RiskPercentSwing:RiskPercentMultiDay);
   if(riskPercent<=0) return 0;
   double riskCash=AccountEquity()*riskPercent*riskMultiplier/100.0;
   double tickValue=MarketInfo(Symbol(),MODE_TICKVALUE);
   double tickSizePrice=MarketInfo(Symbol(),MODE_TICKSIZE)*Point;
   double distance=MathAbs(entry-sl);
   if(tickValue<=0 || tickSizePrice<=0 || distance<=0) return 0;
   double lots=riskCash/(distance/tickSizePrice*tickValue);
   if(lots<minLot) return 0;
   lots=MathFloor(lots/step)*step;
   if(lots<minLot) return 0;
   lots=MathMin(maxLot,lots);
   return NormalizeDouble(lots,lotDigits);
}

void PollSignals() {
   if(!EnableAutoTrading) return;
   if(!IsConnected() || !IsTradeAllowed()) return;
   if(RequireExactAccount && (ExpectedAccountNumber<=0 || AccountNumber()!=ExpectedAccountNumber || AccountServer()!=ExpectedServer)) return;
   int tradeMode=(int)AccountInfoInteger(ACCOUNT_TRADE_MODE);
   if(!AllowDemoAccount && tradeMode==ACCOUNT_TRADE_MODE_DEMO) return;
   if(!AllowLiveAccount && tradeMode==ACCOUNT_TRADE_MODE_REAL) return;
   string baseSymbol=BaseSymbol();
   if(baseSymbol!="EURUSD" && baseSymbol!="GBPUSD" && baseSymbol!="USDJPY") return;
   if(MarketInfo(Symbol(),MODE_SPREAD)>MaxSpreadPoints) return;
   if(CountMine()>=MaxOpenPositions) return;

   string response;
   string path="/mt4/poll?account="+IntegerToString(AccountNumber())+
               "&server="+AccountServer()+"&symbol="+baseSymbol;
   if(!Http("GET",path,"",response)) return;
   string id=JsonValue(response,"signal_id");
   if(id=="" || id==g_lastSignalId || JsonValue(response,"status")!="queued") return;

   int priorTicket=FindSignalTicket(id);
   if(priorTicket>0) {
      string priorAck="{\"signal_id\":\""+id+"\",\"ticket\":"+IntegerToString(priorTicket)+
                      ",\"status\":\"executed\",\"account\":"+IntegerToString(AccountNumber())+",\"server\":\""+AccountServer()+"\"}";
      string priorIgnored;
      Http("POST","/mt4/ack",priorAck,priorIgnored);
      g_lastSignalId=id;
      return;
   }

   if(JsonValue(response,"source")!="elia_quant") return;
   double expiresAt=JNum(response,"expires_at");
   if(expiresAt<=0 || (double)TimeGMT()>(expiresAt)) return;
   if(JsonValue(response,"symbol")!=baseSymbol) return;
   string mode=JsonValue(response,"mode");
   if(!ModeEnabled(mode)) return;
   string side=JsonValue(response,"side");
   StringToUpper(side);
   double entry=JNum(response,"entry");
   double sl=JNum(response,"sl");
   double tp=JNum(response,"tp");
   double riskMultiplier=JNum(response,"risk_multiplier");
   if(riskMultiplier<=0 || riskMultiplier>1.0) return;
   if(entry<=0 || sl<=0 || tp<=0 || (side!="BUY" && side!="SELL")) return;

   RefreshRates();
   double price=(side=="BUY" ? Ask : Bid);
   double pip=PipSize();
   StringToLower(mode);
   double maxDeviation=(mode=="scalp" ? MaxEntryDeviationScalpPips :
                        mode=="swing" ? MaxEntryDeviationSwingPips : MaxEntryDeviationMultiDayPips);
   if(pip<=0 || MathAbs(price-entry)/pip>maxDeviation) return;
   if((side=="BUY" && (sl>=price || tp<=price)) ||
      (side=="SELL" && (sl<=price || tp>=price))) return;

   int digits=(int)MarketInfo(Symbol(),MODE_DIGITS);
   price=NormalizeDouble(price,digits);
   sl=NormalizeDouble(sl,digits);
   tp=NormalizeDouble(tp,digits);
   double minStop=MarketInfo(Symbol(),MODE_STOPLEVEL)*Point;
   if(MathAbs(price-sl)<minStop || MathAbs(tp-price)<minStop) return;

   double lots=LotsForRisk(price,sl,mode,riskMultiplier);
   if(lots<=0) return;
   int orderType=(side=="BUY" ? OP_BUY : OP_SELL);
   if(AccountFreeMarginCheck(Symbol(),orderType,lots)<=0) return;

   string comment="ELIA:"+StringSubstr(id,0,20);
   int ticket=OrderSend(Symbol(),orderType,lots,price,SlippagePoints,sl,tp,
                        comment,MagicNumber,0,clrNONE);
   if(ticket>0) {
      g_lastSignalId=id;
      string ack="{\"signal_id\":\""+id+"\",\"ticket\":"+IntegerToString(ticket)+
                 ",\"status\":\"executed\",\"account\":"+IntegerToString(AccountNumber())+",\"server\":\""+AccountServer()+"\"}";
      string ignored;
      Http("POST","/mt4/ack",ack,ignored);
      Print("ELIA signal executed id=",id," ticket=",ticket);
   } else {
      Print("ELIA OrderSend failed: ",GetLastError());
   }
}

void ManagePositions() {
   for(int i=OrdersTotal()-1;i>=0;i--) {
      if(!OrderSelect(i,SELECT_BY_POS,MODE_TRADES) ||
         OrderMagicNumber()!=MagicNumber || OrderSymbol()!=Symbol()) continue;
      if(OrderType()!=OP_BUY && OrderType()!=OP_SELL) continue;
      double risk=MathAbs(OrderOpenPrice()-OrderStopLoss());
      if(risk<=0) continue;
      RefreshRates();
      double gain=(OrderType()==OP_BUY ? Bid-OrderOpenPrice() : OrderOpenPrice()-Ask);
      double newSL=OrderStopLoss();
      if(EnableBreakEven && gain>=BreakEvenAtR*risk) {
         double be=OrderOpenPrice();
         if((OrderType()==OP_BUY && be>newSL) ||
            (OrderType()==OP_SELL && (newSL==0 || be<newSL))) newSL=be;
      }
      if(EnableTrailing && gain>=TrailAtR*risk) {
         double tr=(OrderType()==OP_BUY ? Bid-TrailDistanceR*risk : Ask+TrailDistanceR*risk);
         if((OrderType()==OP_BUY && tr>newSL) ||
            (OrderType()==OP_SELL && (newSL==0 || tr<newSL))) newSL=tr;
      }
      if(newSL!=OrderStopLoss()) {
         bool modified=OrderModify(OrderTicket(),OrderOpenPrice(),
                    NormalizeDouble(newSL,Digits),OrderTakeProfit(),0,clrNONE);
         if(!modified) Print("ELIA OrderModify failed ticket=",OrderTicket()," error=",GetLastError());
      }
   }
}

void UpdateDayBaseline() {
   datetime now=TimeCurrent();
   int day=TimeDayOfYear(now);
   int week=TimeYear(now)*54 + (TimeDayOfYear(now)-((TimeDayOfWeek(now)+6)%7))/7;
   if(day!=g_dayOfYear) { g_dayOfYear=day; g_dayStartEquity=AccountEquity(); }
   if(week!=g_weekOfYear) { g_weekOfYear=week; g_weekStartEquity=AccountEquity(); }
}

bool DailyGuard() {
   UpdateDayBaseline();
   if(ReferenceCapital<=0) return false;
   double totalChange=(AccountEquity()-ReferenceCapital)/ReferenceCapital*100.0;
   if((TotalProfitTargetPercent>0 && totalChange>=TotalProfitTargetPercent) || totalChange<=-TotalMaxLossPercent) return false;
   if(g_dayStartEquity>0) {
      double dailyChange=(AccountEquity()-g_dayStartEquity)/g_dayStartEquity*100.0;
      if(DailyProfitStopPercent>0 && dailyChange>=DailyProfitStopPercent) return false;
      if(DailyLossStopPercent>0 && dailyChange<=-DailyLossStopPercent) return false;
   }
   if(g_weekStartEquity>0) {
      double weeklyChange=(AccountEquity()-g_weekStartEquity)/g_weekStartEquity*100.0;
      if(WeeklyProfitStopPercent>0 && weeklyChange>=WeeklyProfitStopPercent) return false;
      if(WeeklyLossStopPercent>0 && weeklyChange<=-WeeklyLossStopPercent) return false;
   }
   return true;
}

int OnInit() {
   if(StringLen(ELIA_API_TOKEN)<24 || StringFind(ELIA_API_BASE,"https://")!=0)
      Print("Set ELIA_API_BASE HTTPS and ELIA_API_TOKEN; EA stays idle.");
   EventSetTimer(MathMax(1,PollSeconds));
   UpdateDayBaseline();
   Print("ELIA QUANT MT4 initialized. Add bridge host to MT4 WebRequest allowlist.");
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason) { EventKillTimer(); }
void OnTimer() { ManagePositions(); if(DailyGuard()) PollSignals(); }
void OnTick() { ManagePositions(); }
