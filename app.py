import streamlit as st
import yfinance as yf
import pandas as pd
from datetime import datetime, timedelta, date
import math
import mplfinance as mpf
import matplotlib.pyplot as plt

# ---------- 設定頁面配置 (必須在第一行) ----------
st.set_page_config(
    page_title="美股籌碼分析大師",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------- 核心運算邏輯 (與原版相同，但移除 GUI 綁定) ----------

@st.cache_data(ttl=3600) # 快取功能，避免重複下載，提升手機體驗
def download_data(ticker, start_date, end_date):
    """下載股票資料並做基礎清洗"""
    try:
        # 計算天數，決定要用多細的時間週期
        d_start = start_date if isinstance(start_date, date) else start_date.date()
        d_end = end_date if isinstance(end_date, date) else end_date.date()
        delta_days = (d_end - d_start).days

        interval = "1d"
        # 手機版為了速度，我們稍微放寬，最近 50 天才看小時線
        if delta_days < 50: 
            interval = "60m"
        
        # 下載
        df = yf.download(ticker, start=start_date, end=end_date, interval=interval, progress=False, auto_adjust=False, multi_level_index=False)
        
        if df.empty: return None

        # 處理 MultiIndex
        if isinstance(df.columns, pd.MultiIndex):
            if df.columns.nlevels > 1:
                df.columns = df.columns.droplevel(1)

        # 確保欄位存在
        required_cols = ['Close', 'Volume', 'High', 'Low', 'Open']
        for col in required_cols:
            if col not in df.columns: return None

        return df
    except Exception as e:
        return None

def compute_profile_and_stats(df):
    """計算 POC, VAH, VAL, VWAP"""
    try:
        close = df['Close']
        vol = df['Volume']
        
        # 1. Volume Profile
        price_range = close.max() - close.min()
        if price_range <= 0: return None
        
        bin_width = price_range / 150
        price_bins = (close / bin_width).round() * bin_width
        
        vp_df = pd.DataFrame({"price": price_bins, "vol": vol})
        grouped = vp_df.groupby("price", as_index=False)["vol"].sum().sort_values("price").reset_index(drop=True)
        
        total_vol = grouped["vol"].sum()
        poc_idx = grouped["vol"].idxmax()
        poc_price = grouped.loc[poc_idx, "price"]
        
        target_vol = total_vol * 0.7
        accumulated = grouped.loc[poc_idx, "vol"]
        lower_idx = upper_idx = poc_idx
        
        # 簡單擴展演算法
        while accumulated < target_vol:
            # 邊界檢查
            if lower_idx <= 0 and upper_idx >= len(grouped)-1: break
            
            down_vol = grouped.loc[lower_idx-1, "vol"] if lower_idx > 0 else 0
            up_vol = grouped.loc[upper_idx+1, "vol"] if upper_idx < len(grouped)-1 else 0
            
            if up_vol >= down_vol:
                upper_idx += 1
                accumulated += up_vol
            else:
                lower_idx -= 1
                accumulated += down_vol
                
        val_price = grouped.loc[lower_idx, "price"]
        vah_price = grouped.loc[upper_idx, "price"]

        # 2. VWAP & Std
        vp = close * vol
        vwap = vp.sum() / vol.sum()
        variance = (vol * (close - vwap)**2).sum() / vol.sum()
        stdev = math.sqrt(variance)
        
        return {
            "poc": poc_price, "val": val_price, "vah": vah_price,
            "vwap": vwap, "stdev": stdev, "current": close.iloc[-1]
        }
    except:
        return None

# ---------- UI 介面設計 (Mobile Friendly) ----------

# 側邊欄：設定區
with st.sidebar:
    st.header("⚙️ 參數設定")
    input_tickers = st.text_area("輸入美股代號 (空白分隔)", "NVDA TSLA AAPL AMD", height=100)
    
    col1, col2 = st.columns(2)
    with col1:
        start_date = st.date_input("開始日期", datetime.now() - timedelta(days=60))
    with col2:
        end_date = st.date_input("結束日期", datetime.now()) # End date inclusive adjustment handled later
    
    run_btn = st.button("🚀 開始分析", use_container_width=True, type="primary")

# 主畫面
st.title("📈 美股籌碼透視")
st.caption("Volume Profile (POC/VAL/VAH) & VWAP 分析系統")

if run_btn:
    tickers = [t.strip().upper() for t in input_tickers.replace(",", " ").split() if t.strip()]
    
    if not tickers:
        st.error("請輸入至少一個股票代號")
    else:
        # 進度條
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        results = []
        end_date_adj = end_date + timedelta(days=1)
        
        for i, t in enumerate(tickers):
            status_text.text(f"正在分析 {t} ...")
            df = download_data(t, start_date, end_date_adj)
            
            if df is not None:
                stats = compute_profile_and_stats(df)
                if stats:
                    # 邏輯判斷
                    status = "盤整"
                    color = "grey"
                    if stats['current'] > stats['vah']:
                        status = "🔥 多頭突破"
                        color = "red"
                    elif stats['current'] < stats['val']:
                        status = "❄️ 空頭跌破"
                        color = "green"
                    elif abs(stats['current'] - stats['poc']) / stats['poc'] < 0.01:
                        status = "⚖️ 測試 POC"
                        color = "orange"
                    
                    dev_pct = (stats['current'] - stats['vwap']) / stats['vwap'] * 100
                    
                    results.append({
                        "代號": t,
                        "現價": stats['current'],
                        "狀態": status,
                        "乖離率(%)": round(dev_pct, 2),
                        "POC": round(stats['poc'], 2),
                        "VAH": round(stats['vah'], 2),
                        "VAL": round(stats['val'], 2),
                        "VWAP": round(stats['vwap'], 2),
                        "_df": df, # 隱藏欄位放原始資料供畫圖
                        "_stats": stats
                    })
            progress_bar.progress((i + 1) / len(tickers))
            
        progress_bar.empty()
        status_text.empty()

        if results:
            # 轉換為 DataFrame 顯示表格
            res_df = pd.DataFrame(results)
            display_df = res_df.drop(columns=["_df", "_stats"]) # 不顯示原始資料物件
            
            # 使用 Streamlit 的互動表格
            st.subheader("📊 分析結果總表")
            st.dataframe(
                display_df.style.format({
                    "現價": "{:.2f}", "POC": "{:.2f}", "VAH": "{:.2f}", 
                    "VAL": "{:.2f}", "VWAP": "{:.2f}", "乖離率(%)": "{:.2f}"
                }).applymap(lambda v: 'color: red; font-weight: bold' if '多頭' in str(v) else ('color: green; font-weight: bold' if '空頭' in str(v) else ''), subset=['狀態']),
                use_container_width=True,
                height=300
            )
            
            st.markdown("---")
            st.subheader("🕯️ 互動式 K 線圖")
            
            # 選擇要查看的股票
            selected_ticker = st.selectbox("選擇要查看詳情的股票", [r['代號'] for r in results])
            
            # 找出對應的資料
            target_data = next(item for item in results if item["代號"] == selected_ticker)
            df_chart = target_data['_df']
            s = target_data['_stats']
            
            # 繪圖
            title = f"{selected_ticker} - {s['current']:.2f} ({target_data['狀態']})"
            
            # 設定 mplfinance 風格 (適合手機的深色模式)
            mc = mpf.make_marketcolors(up='r', down='g', inherit=True)
            s_style = mpf.make_mpf_style(base_mpf_style='nightclouds', marketcolors=mc)
            
            fig, axlist = mpf.plot(
                df_chart, type='candle', style=s_style, volume=True,
                title=title,
                hlines=dict(hlines=[s['val'], s['poc'], s['vah'], s['vwap']], 
                            colors=['g', 'r', 'g', 'b'], 
                            linestyle=['--', '-', '--', '-'], 
                            linewidths=[1, 2, 1, 1.5], alpha=0.8),
                returnfig=True, figsize=(10, 6)
            )
            
            # 增加圖例文字
            ax = axlist[0]
            ax.text(0, s['vah'], " VAH", color='lightgreen', fontsize=8, transform=ax.get_yaxis_transform())
            ax.text(0, s['val'], " VAL", color='lightgreen', fontsize=8, verticalalignment='top', transform=ax.get_yaxis_transform())
            ax.text(0, s['poc'], " POC", color='red', fontsize=8, transform=ax.get_yaxis_transform())
            
            st.pyplot(fig)
            
            # 顯示關鍵數據卡片
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("POC (籌碼核心)", f"{s['poc']:.2f}")
            c2.metric("VAH (壓力)", f"{s['vah']:.2f}")
            c3.metric("VAL (支撐)", f"{s['val']:.2f}")
            c4.metric("VWAP (均價)", f"{s['vwap']:.2f}")

        else:
            st.warning("查無資料，請檢查代號或網路連線。")

else:
    st.info("👈 請在左側設定參數並按下「開始分析」")