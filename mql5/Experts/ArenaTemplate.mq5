//+------------------------------------------------------------------+
//|                                              ArenaTemplate.mq5   |
//|  Arena of Systems - standard template for coding a system        |
//|  so every system is tested under the same rules.                 |
//|                                                                  |
//|  To add a new system: only edit GetSignal() (and, if needed,     |
//|  the indicator handles in OnInit). Risk, stops and the trade     |
//|  loop stay identical across systems so results are comparable.   |
//+------------------------------------------------------------------+
#property copyright "Arena of Systems"
#property version   "1.00"
#property strict

#include <Trade/Trade.mqh>

//--- common inputs (identical for every system under test)
input group "Arena - common settings"
input long   InpMagic            = 20260001; // Magic number (unique per system)
input double InpRiskPercent      = 1.0;      // Risk per trade, % of balance
input int    InpStopLossPoints   = 300;      // Stop loss, points
input int    InpTakeProfitPoints = 600;      // Take profit, points (0 = none)
input int    InpMaxSpreadPoints  = 50;       // Skip entries above this spread
input bool   InpOneTradeAtATime  = true;     // At most one open position

//--- system-specific inputs (sample: moving-average cross)
input group "System - specific settings"
input int    InpFastMA = 20;                 // Fast MA period
input int    InpSlowMA = 50;                 // Slow MA period

CTrade   trade;
int      hFast = INVALID_HANDLE;
int      hSlow = INVALID_HANDLE;
datetime lastBarTime = 0;

//+------------------------------------------------------------------+
int OnInit()
  {
   trade.SetExpertMagicNumber(InpMagic);

   hFast = iMA(_Symbol, _Period, InpFastMA, 0, MODE_EMA, PRICE_CLOSE);
   hSlow = iMA(_Symbol, _Period, InpSlowMA, 0, MODE_EMA, PRICE_CLOSE);
   if(hFast == INVALID_HANDLE || hSlow == INVALID_HANDLE)
      return INIT_FAILED;

   return INIT_SUCCEEDED;
  }

//+------------------------------------------------------------------+
void OnDeinit(const int reason)
  {
   if(hFast != INVALID_HANDLE) IndicatorRelease(hFast);
   if(hSlow != INVALID_HANDLE) IndicatorRelease(hSlow);
  }

//+------------------------------------------------------------------+
//| Signal: +1 buy, -1 sell, 0 nothing.                              |
//| Only use CLOSED bars (shift >= 1): reading bar 0 lets the signal |
//| change after the fact, which is exactly the repainting that      |
//| Stage 1 of the Arena rejects.                                    |
//+------------------------------------------------------------------+
int GetSignal()
  {
   double fast[], slow[];
   ArraySetAsSeries(fast, true);
   ArraySetAsSeries(slow, true);
   if(CopyBuffer(hFast, 0, 1, 2, fast) < 2) return 0;
   if(CopyBuffer(hSlow, 0, 1, 2, slow) < 2) return 0;

   // fast[0]/slow[0] = last closed bar, fast[1]/slow[1] = the bar before
   if(fast[1] <= slow[1] && fast[0] > slow[0]) return  1;
   if(fast[1] >= slow[1] && fast[0] < slow[0]) return -1;
   return 0;
  }

//+------------------------------------------------------------------+
bool IsNewBar()
  {
   datetime t = iTime(_Symbol, _Period, 0);
   if(t == lastBarTime) return false;
   lastBarTime = t;
   return true;
  }

//+------------------------------------------------------------------+
int CountMyPositions()
  {
   int n = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) == _Symbol &&
         PositionGetInteger(POSITION_MAGIC) == InpMagic)
         n++;
     }
   return n;
  }

//+------------------------------------------------------------------+
//| Lot size so that hitting the stop loses InpRiskPercent of        |
//| balance, rounded down to the broker's volume step.               |
//+------------------------------------------------------------------+
double LotsForRisk()
  {
   double balance   = AccountInfoDouble(ACCOUNT_BALANCE);
   double riskMoney = balance * InpRiskPercent / 100.0;
   double tickValue = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE);
   double tickSize  = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double slPrice   = InpStopLossPoints * _Point;
   if(tickValue <= 0 || tickSize <= 0 || slPrice <= 0) return 0;

   double lossPerLot = slPrice / tickSize * tickValue;
   double lots = riskMoney / lossPerLot;

   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   lots = MathFloor(lots / step) * step;
   if(lots < vmin) return 0;
   return MathMin(lots, vmax);
  }

//+------------------------------------------------------------------+
void OnTick()
  {
   if(!IsNewBar()) return;
   if(InpOneTradeAtATime && CountMyPositions() > 0) return;

   long spread = SymbolInfoInteger(_Symbol, SYMBOL_SPREAD);
   if(spread > InpMaxSpreadPoints) return;

   int signal = GetSignal();
   if(signal == 0) return;

   double lots = LotsForRisk();
   if(lots <= 0) return;

   if(signal > 0)
     {
      double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      double sl  = ask - InpStopLossPoints * _Point;
      double tp  = InpTakeProfitPoints > 0 ? ask + InpTakeProfitPoints * _Point : 0;
      trade.Buy(lots, _Symbol, ask, sl, tp, "arena");
     }
   else
     {
      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
      double sl  = bid + InpStopLossPoints * _Point;
      double tp  = InpTakeProfitPoints > 0 ? bid - InpTakeProfitPoints * _Point : 0;
      trade.Sell(lots, _Symbol, bid, sl, tp, "arena");
     }
  }

//+------------------------------------------------------------------+
//| Custom optimisation criterion: profit factor penalised by        |
//| drawdown, zero when there are too few trades to mean anything.   |
//+------------------------------------------------------------------+
double OnTester()
  {
   double trades = TesterStatistics(STAT_TRADES);
   double pf     = TesterStatistics(STAT_PROFIT_FACTOR);
   double ddPct  = TesterStatistics(STAT_EQUITY_DDREL_PERCENT);
   if(trades < 100) return 0;
   return pf * (1.0 - MathMin(ddPct, 99.0) / 100.0);
  }
//+------------------------------------------------------------------+
