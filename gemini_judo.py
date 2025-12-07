import pandas as pd
import glob
import os
import numpy as np

def load_latest_file():
    """요청하신 파일 로딩 로직"""
    # Search in '1.aistock' directory first
    ohlcv_files = glob.glob(os.path.join('1.aistock', 'naver_ohlcv_*_final.csv'))
    
    if not ohlcv_files:
        # If not found in '1.aistock', search in current directory for specific pattern
        ohlcv_files = glob.glob('naver_ohlcv_*_final.csv')
    
    if not ohlcv_files:
        # Fallback to any CSV in '1.aistock'
        ohlcv_files = glob.glob(os.path.join('1.aistock', '*.csv'))

    if not ohlcv_files:
        # Fallback to any CSV in current directory
        ohlcv_files = glob.glob('*.csv')

    if not ohlcv_files:
        print("CSV 파일이 없습니다.")
        return None
    
    # 수정일 기준 최신 파일 정렬
    latest_file = max(ohlcv_files, key=os.path.getmtime)
    print(f"Reading file: {latest_file}")
    return latest_file

def backtest_strategy(file_path):
    # 데이터 로드 (날짜 파싱 포함)
    try:
        df = pd.read_csv(file_path)
        # 컬럼명 공백 제거 및 소문자 변환 (호환성)
        df.columns = [c.strip().lower() for c in df.columns]
    except Exception as e:
        print(f"파일 읽기 오류: {e}")
        return

    # 필수 컬럼 확인
    required_cols = ['open', 'high', 'low', 'close', 'volume']
    if not all(col in df.columns for col in required_cols):
        print("필수 컬럼(open, high, low, close, volume)이 부족합니다.")
        return

    # --- [지표 계산] ---
    # 1. 거래대금 (대략적으로 종가 * 거래량)
    df['value'] = df['close'] * df['volume']
    
    # 2. 이동평균선 (가격 및 거래대금)
    df['ma5'] = df['close'].rolling(window=5).mean()
    df['ma20'] = df['close'].rolling(window=20).mean()
    df['vol_ma5'] = df['value'].rolling(window=5).mean() # 5일 평균 거래대금

    # --- [전략 로직: 주도주 눌림목] ---
    # 조건 1: 최근 5일 평균 거래대금이 활발한가? (전체 기간 평균 대비 2배 이상 or 절대금액 설정 가능)
    # 여기서는 "평소 거래대금(20일 평균) 대비 5일 평균이 2배 이상" 급증한 종목으로 정의
    df['vol_ma20'] = df['value'].rolling(window=20).mean()
    condition_active = df['vol_ma5'] > (df['vol_ma20'] * 1.5)

    # 조건 2: 추세가 살아있는가? (20일선 위에 주가 위치)
    condition_trend = df['close'] > df['ma20']

    # 조건 3: 눌림목 발생 (저가가 5일선 이하로 내려오거나 터치함)
    # 뇌동매매 방지를 위해 "떨어질 때" 받습니다.
    condition_dip = df['low'] <= df['ma5']

    # 매수 신호 (모든 조건 만족 시)
    df['buy_signal'] = condition_active & condition_trend & condition_dip

    # --- [백테스팅 시뮬레이션] ---
    balance = 10000000  # 초기 자본금 1,000만원
    position = 0        # 보유 주식 수
    entry_price = 0     # 진입 가격
    
    # 거래 기록
    trades = []

    for i in range(1, len(df) - 1): # 마지막 날은 매도 위해 제외
        # 1. 매도 로직 (보유 중일 때)
        if position > 0:
            current_open = df.iloc[i]['open']
            current_high = df.iloc[i]['high']
            current_low = df.iloc[i]['low']
            
            # 익절: 5% 수익 시 (스윙)
            target_price = entry_price * 1.05
            # 손절: 3% 손실 시 (칼손절)
            stop_price = entry_price * 0.97
            
            sell_price = 0
            
            # 고가가 목표가 도달 시 익절
            if current_high >= target_price:
                # 갭상승으로 목표가 넘어서 시작했으면 시가 매도, 아니면 목표가 매도
                sell_price = max(current_open, target_price)
                balance = position * sell_price
                trades.append({'type': 'sell', 'price': sell_price, 'profit': (sell_price - entry_price)/entry_price, 'reason': 'take_profit'})
                position = 0
            
            # 저가가 손절가 이탈 시 손절 (익절 조건 불만족 시)
            elif current_low <= stop_price:
                sell_price = min(current_open, stop_price) # 갭락이면 시가 매도
                balance = position * sell_price
                trades.append({'type': 'sell', 'price': sell_price, 'profit': (sell_price - entry_price)/entry_price, 'reason': 'stop_loss'})
                position = 0
            
            # 보유 기간 5일 초과 시 시간여행 방지용 매도 (옵션)
            # (여기서는 생략하고 단순화)

        # 2. 매수 로직 (미보유 중일 때)
        if position == 0 and df.iloc[i]['buy_signal']:
            # 매수가는 5일선 가격으로 설정
            target_buy_price = df.iloc[i]['ma5']
            
            if df.iloc[i]['low'] <= target_buy_price:
                actual_buy_price = target_buy_price 
                # (시가와 타겟가 비교 로직은 단순화를 위해 생략)
                
                # --- [수정된 위험 관리 로직] ---
                # 1. 매 거래 시, 현재 잔고의 20%만 투자금으로 사용 (조절 가능: 0.10 ~ 0.30)
                INVESTMENT_RATIO = 0.20
                investment_amount = balance * INVESTMENT_RATIO 
                
                # 2. 투자금 내에서 매수 가능한 주식 수 계산 (수수료 포함)
                count = int(investment_amount / (actual_buy_price * 1.00015))
                
                if count > 0:
                    position = count
                    entry_price = actual_buy_price
                    # 매수대금은 투자금에서 차감
                    balance -= position * actual_buy_price * 1.00015 
                    trades.append({'type': 'buy', 'price': entry_price, 'date': df.iloc[i].name})

    # 최종 자산 평가
    final_balance = balance
    if position > 0:
        final_balance = position * df.iloc[-1]['close']

    # --- [결과 출력] ---
    print("-" * 30)
    print(f"최종 자산: {final_balance:,.0f} 원")
    print(f"수익률: {((final_balance / 10000000) - 1) * 100:.2f} %")
    
    win_trades = [t for t in trades if t['type'] == 'sell' and t['profit'] > 0]
    total_sells = [t for t in trades if t['type'] == 'sell']
    
    if total_sells:
        print(f"승률: {len(win_trades) / len(total_sells) * 100:.2f} % ({len(win_trades)}/{len(total_sells)})")
    else:
        print("매매 기록이 없습니다.")

# 실행부
if __name__ == "__main__":
    file_name = load_latest_file()
    if file_name:
        backtest_strategy(file_name)