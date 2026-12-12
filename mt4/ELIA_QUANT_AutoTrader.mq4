#property strict
#property version   "1.0.0"
#property description "ELIA QUANT MT4 execution bridge. Executes only authenticated ELIA engine signals."

input string ELIA_API_BASE = "https://YOUR-ELIA-QUANT-HOST";
input string ELIA_API_TOKEN = "";
input int    PollSeconds = 3;
input int    SlippagePoints = 20;
input int    MaxSpreadPoints = 35;
input int    MagicNumber = 26121201;
input bool   EnableScalp = true;
input bool   EnableSwing = true;
input bool   EnableMultiDay = true;
input bool   UseRiskPercent = true;
input double RiskPercentPerTrade = 0.50;
input double FixedLots = 0.01;
input double MaxEntryDeviationScalpPips = 5.0;
input double MaxEntryDeviationSwingPips = 20.0;
input double MaxEntryDeviationMultiDayPips = 40.0;
input double ReferenceCapital = 10000.0;
input double TotalProfitTargetPercent = 20.0;
input double TotalMaxLossPercent = 15.0;
input double DailyProfitStopPercent = 0.0;
input double DailyLossStopPercent = 0.0;
input int    MaxOpenPositions = 3;
input bool   EnableBreakEven = true;
input double BreakEvenAtR = 1.0;
input bool   EnableTrailing = true;
input double TrailAtR = 1.5;
input double TrailDistanceR = 0.75;
input bool   AllowLiveAccount = true;
input bool   AllowDemoAccount = true;

string g_lastSignalId = "";
datetime g_lastPoll = 0;
double g_dayStartEquity = 0;
int g_dayOfYear = -1;

string Trim(string s){ StringTrimLeft(s); StringTrimRight(s); return s; }
string JsonValue(string json,string key){
   string needle="\""+key+"\""; int p=StringFind(json,needle); if(p<0)return "";
   p=StringFind(json,":",p); if(p<0)return ""; p++;
   while(p<StringLen(json) && (StringGetCharacter(json,p)==' ' || StringGetCharacter(json,p)=='\"')) p++;
   int e=p; while(e<StringLen(json) && StringGetCharacter(json,e)!=',' && StringGetCharacter(json,e)!='}' && StringGetCharacter(json,e)!='\"')e++;
   return Trim(StringSubstr(json,p,e-p));
}
double JNum(string j,string k){ return StrToDouble(JsonValue(j,k)); }
bool JBool(string j,string k){ string v=JsonValue(j,k); StringToLower(v); return(v=="true" || v=="1"); }
string Url(string path){ string b=ELIA_API_BASE; while(StringLen(b)>0 && StringSubstr(b,StringLen(b)-1,1)=="/")b=StringSubstr(b,0,StringLen(b)-1); return b+path; }

bool Http(string method,string path,string body,string &out){
   if(StringLen(ELIA_API_TOKEN)<24 || StringFind(ELIA_API_BASE,"https://")!=0){ Print("ELIA: configure HTTPS URL and API token."); return false; }
   char data[], result[]; string headers="Content-Type: application/json\r\nAuthorization: Bearer "+ELIA_API_TOKEN+"\r\n";
   if(StringLen(body)>0)StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   string responseHeaders;
   ResetLastError();
   int code=WebRequest(method,Url(path),headers,8000,data,result,responseHeaders);
   if(code<200 || code>=300){ Print("ELIA HTTP error=",code," terminal=",GetLastError()," body=",CharArrayToString(result)); return false; }
   out=CharArrayToString(result,0,-1,CP_UTF8); return true;
}
int CountMine(){
   int n=0; for(int i=OrdersTotal()-1;i>=0;i--) if(OrderSelect(i,SELECT_BY_POS,MODE_TRADES))
      if(OrderMagicNumber()==MagicNumber) n++;
   return n;
}
int FindSignalTicket(string id){
   string tag="ELIA:"+StringSubstr(id,0,20);
   for(int pool=0;pool<2;pool++){
      int total=(pool==0?OrdersTotal():OrdersHistoryTotal());
      for(int i=total-1;i>=0;i--){
         if(!OrderSelect(i,SELECT_BY_POS,(pool==0?MODE_TRADES:MODE_HISTORY)))continue;
         if(OrderMagicNumber()==MagicNumber && StringFind(OrderComment(),tag)==0)
            return OrderTicket();
      }
   }
   return -1;
}
double LotsForRisk(double entry,double sl){
   if(!UseRiskPercent)return FixedLots;
   double risk=AccountEquity()*RiskPercentPerTrade/100.0;
   double tick=MarketInfo(Symbol(),MODE_TICKVALUE), size=MarketInfo(Symbol(),MODE_TICKSIZE);
   double distance=MathAbs(entry-sl);
   if(tick<=0 || size<=0 || distance<=0)return 0;
   double lots=risk/(distance/size*tick);
   double step=MarketInfo(Symbol(),MODE_LOTSTEP), minLot=MarketInfo(Symbol(),MODE_MINLOT), maxLot=MarketInfo(Symbol(),MODE_MAXLOT);
   lots=MathFloor(lots/step)*step; lots=MathMax(minLot,MathMin(maxLot,lots));
   return NormalizeDouble(lots,2);
}
bool ModeEnabled(string mode){
   StringToLower(mode);
   if(mode=="scalp")return EnableScalp;
   if(mode=="swing")return EnableSwing;
   if(mode=="multiday" || mode=="multi_day" || mode=="multi-day")return EnableMultiDay;
   return false;
}
void PollSignals(){
   if(!IsConnected() || !IsTradeAllowed())return;
   if(!AllowDemoAccount && AccountInfoInteger(ACCOUNT_TRADE_MODE)==ACCOUNT_TRADE_MODE_DEMO)return;
   if(!AllowLiveAccount && AccountInfoInteger(ACCOUNT_TRADE_MODE)==ACCOUNT_TRADE_MODE_REAL)return;
   if(MarketInfo(Symbol(),MODE_SPREAD)>MaxSpreadPoints)return;
   if(CountMine()>=MaxOpenPositions)return;
   string response;
   string brokerSymbol=Symbol(); StringToUpper(brokerSymbol);\n   string baseSymbol=StringSubstr(brokerSymbol,0,6);\n   if(baseSymbol!="EURUSD" && baseSymbol!="GBPUSD" && baseSymbol!="USDJPY")return;\n   string path="/mt4/poll?account="+IntegerToString(AccountNumber())+"&server="+AccountServer()+"&symbol="+baseSymbol;
   if(!Http("GET",path,"",response))return;
   string id=JsonValue(response,"signal_id");
   if(id=="" || id==g_lastSignalId || JsonValue(response,"status")!="queued")return;
   int priorTicket=FindSignalTicket(id);
   if(priorTicket>0){
      string priorAck="{\\"signal_id\\":\\""+id+"\\",\\"ticket\\":"+IntegerToString(priorTicket)+",\\"status\\":\\"executed\\",\\"account\\":"+IntegerToString(AccountNumber())+"}";
      string priorIgnored; Http("POST","/mt4/ack",priorAck,priorIgnored); g_lastSignalId=id; return;
   }
   if(JsonValue(response,"source")!="elia_quant")return;
   if(!ModeEnabled(JsonValue(response,"mode")))return;
   string side=JsonValue(response,"side"); StringToUpper(side);
   double sl=JNum(response,"sl"), tp=JNum(response,"tp");
   if(sl<=0 || tp<=0 || (side!="BUY" && side!="SELL"))return;
   RefreshRates(); double price=(side=="BUY"?Ask:Bid);
   if((side=="BUY" && (sl>=price || tp<=price)) || (side=="SELL" && (sl<=price || tp>=price)))return;
   int digits=(int)MarketInfo(Symbol(),MODE_DIGITS);
   price=NormalizeDouble(price,digits); sl=NormalizeDouble(sl,digits); tp=NormalizeDouble(tp,digits);
   double lots=LotsForRisk(price,sl); if(lots<=0)return;
   double margin=AccountFreeMarginCheck(Symbol(),(side=="BUY"?OP_BUY:OP_SELL),lots);
   if(margin<=0)return;
   string comment="ELIA:"+StringSubstr(id,0,20);
   int ticket=OrderSend(Symbol(),(side=="BUY"?OP_BUY:OP_SELL),lots,price,SlippagePoints,sl,tp,comment,MagicNumber,0,clrNONE);
   if(ticket>0){
      g_lastSignalId=id;
      string ack="{\"signal_id\":\""+id+"\",\"ticket\":"+IntegerToString(ticket)+",\"status\":\"executed\",\"account\":"+IntegerToString(AccountNumber())+"}";
      string ignored; Http("POST","/mt4/ack",ack,ignored);
      Print("ELIA signal executed id=",id," ticket=",ticket);
   } else Print("ELIA OrderSend failed: ",GetLastError());
}
void ManagePositions(){
   for(int i=OrdersTotal()-1;i>=0;i--){
      if(!OrderSelect(i,SELECT_BY_POS,MODE_TRADES) || OrderMagicNumber()!=MagicNumber || OrderSymbol()!=Symbol())continue;
      double risk=MathAbs(OrderOpenPrice()-OrderStopLoss()); if(risk<=0)continue;
      RefreshRates();
      double gain=(OrderType()==OP_BUY?Bid-OrderOpenPrice():OrderOpenPrice()-Ask);
      double newSL=OrderStopLoss();
      if(EnableBreakEven && gain>=BreakEvenAtR*risk){
         double be=OrderOpenPrice();
         if((OrderType()==OP_BUY && be>newSL) || (OrderType()==OP_SELL && (newSL==0 || be<newSL)))newSL=be;
      }
      if(EnableTrailing && gain>=TrailAtR*risk){
         double tr=(OrderType()==OP_BUY?Bid-TrailDistanceR*risk:Ask+TrailDistanceR*risk);
         if((OrderType()==OP_BUY && tr>newSL) || (OrderType()==OP_SELL && (newSL==0 || tr<newSL)))newSL=tr;
      }
      if(newSL!=OrderStopLoss())OrderModify(OrderTicket(),OrderOpenPrice(),NormalizeDouble(newSL,Digits),OrderTakeProfit(),0,clrNONE);
   }
}
void UpdateDayBaseline(){
   datetime now=TimeCurrent(); int d=TimeDayOfYear(now);
   if(d!=g_dayOfYear){g_dayOfYear=d;g_dayStartEquity=AccountEquity();}
}
bool DailyGuard(){
   UpdateDayBaseline();
   double capital=ReferenceCapital;
   if(capital<=0)return false;
   double totalChange=(AccountEquity()-capital)/capital*100.0;
   if(totalChange>=TotalProfitTargetPercent || totalChange<=-TotalMaxLossPercent)return false;
   if(g_dayStartEquity>0){
      double dailyChange=(AccountEquity()-g_dayStartEquity)/g_dayStartEquity*100.0;
      if(DailyProfitStopPercent>0 && dailyChange>=DailyProfitStopPercent)return false;
      if(DailyLossStopPercent>0 && dailyChange<=-DailyLossStopPercent)return false;
   }
   return true;
}
int OnInit(){
   if(StringLen(ELIA_API_TOKEN)<24 || StringFind(ELIA_API_BASE,"https://")!=0){Print("Set ELIA_API_BASE HTTPS and ELIA_API_TOKEN; EA stays idle.");}
   EventSetTimer(MathMax(1,PollSeconds)); UpdateDayBaseline();
   Print("ELIA QUANT MT4 bridge initialized. Add API URL to MT4 WebRequest allowlist."); return INIT_SUCCEEDED;
}
void OnDeinit(const int reason){EventKillTimer();}
void OnTimer(){ManagePositions(); if(DailyGuard())PollSignals();}
void OnTick(){ManagePositions();}
