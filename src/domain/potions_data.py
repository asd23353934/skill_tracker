"""藥水／食物資料 —— 由 scripts/gen_potions.py 產生，請勿手改。

名稱／補量／售價來自巴哈 Artale 板的藥水店價格整理表：
https://forum.gamer.com.tw/C.php?bsn=79354&snA=1254
圖示與補量對照取自 maplestory.io GMS v83。
產生日期：2026-12-09

收錄 47 款（HP 24／MP 15／複合 8），**只收補血補魔的補品**
—— 增益食物、治療藥、變身祕藥都不在整理表上，所以不收。

price 是**藥水店實際售價**，取整理表裡最便宜那間店的價（防衛本部／玩具城
那幾間比其餘地圖便宜約 5%）。wz_price 是遊戲資料的基準價，只留著當對照，
**不要拿它推算售價** —— 推算會失準（鹽味拉麵 WZ 225，店裡賣 550）。
market=True 表 NPC 不賣、價格取自玩家市場（會過時），trade_block=True 表不可交易。
hp/mp 為固定補量，hp_pct/mp_pct 為百分比回復（看角色最大值，無固定 CP）。
圖示在 images/potion_icons/<id>.png。
"""

GUIDE_URL = 'https://forum.gamer.com.tw/C.php?bsn=79354&snA=1254'

KIND_HP = "hp"
KIND_MP = "mp"
KIND_BOTH = "both"

# 道具名 → 資料
POTIONS: dict[str, dict] = {
    '蘋果': {'id': 2010000, 'price': 28, 'wz_price': 15, 'market': False, 'trade_block': False, 'hp': 30, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '紅色藥水': {'id': 2000000, 'price': 47, 'wz_price': 25, 'market': False, 'trade_block': False, 'hp': 50, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '雞蛋': {'id': 2010002, 'price': 47, 'wz_price': 25, 'market': False, 'trade_block': False, 'hp': 50, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '烤肉': {'id': 2010001, 'price': 106, 'wz_price': 53, 'market': False, 'trade_block': False, 'hp': 100, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '橘色藥水': {'id': 2000001, 'price': 152, 'wz_price': 80, 'market': False, 'trade_block': False, 'hp': 150, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '炸雞': {'id': 2020001, 'price': 209, 'wz_price': 110, 'market': False, 'trade_block': False, 'hp': 200, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '白色藥水': {'id': 2000002, 'price': 304, 'wz_price': 160, 'market': False, 'trade_block': False, 'hp': 300, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '大熱狗': {'id': 2020005, 'price': 304, 'wz_price': 160, 'market': False, 'trade_block': False, 'hp': 300, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '披薩': {'id': 2020003, 'price': 427, 'wz_price': 225, 'market': False, 'trade_block': False, 'hp': 400, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '漢堡': {'id': 2020004, 'price': 427, 'wz_price': 225, 'market': False, 'trade_block': False, 'hp': 400, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '熱狗堡': {'id': 2020006, 'price': 503, 'wz_price': 265, 'market': False, 'trade_block': False, 'hp': 500, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '鹽味拉麵': {'id': 2022020, 'price': 550, 'wz_price': 225, 'market': False, 'trade_block': False, 'hp': 500, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '豚骨拉麵': {'id': 2022019, 'price': 850, 'wz_price': 425, 'market': False, 'trade_block': False, 'hp': 800, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '喇沙': {'id': 2022203, 'price': 800, 'wz_price': 400, 'market': False, 'trade_block': False, 'hp': 800, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '烤鰻魚': {'id': 2022003, 'price': 1045, 'wz_price': 550, 'market': False, 'trade_block': False, 'hp': 1000, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '拉麵': {'id': 2022017, 'price': 1100, 'wz_price': 550, 'market': False, 'trade_block': False, 'hp': 1000, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '檳城蝦麵': {'id': 2022204, 'price': 1200, 'wz_price': 600, 'market': False, 'trade_block': False, 'hp': 1200, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '中華拉麵': {'id': 2022018, 'price': 1600, 'wz_price': 800, 'market': False, 'trade_block': False, 'hp': 1500, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '胡蘿蔔蛋糕': {'id': 2022205, 'price': 1800, 'wz_price': 900, 'market': False, 'trade_block': False, 'hp': 1800, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '棒冰棒': {'id': 2001001, 'price': 2185, 'wz_price': 1150, 'market': False, 'trade_block': False, 'hp': 2000, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '雞腿飯': {'id': 2022206, 'price': 2200, 'wz_price': 1100, 'market': False, 'trade_block': False, 'hp': 2200, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '沙嗲': {'id': 2022207, 'price': 2600, 'wz_price': 1300, 'market': False, 'trade_block': False, 'hp': 2600, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '乳酪': {'id': 2020012, 'price': 4500, 'wz_price': 2250, 'market': False, 'trade_block': False, 'hp': 4000, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '馴鹿奶': {'id': 2020013, 'price': 5600, 'wz_price': 2750, 'market': False, 'trade_block': False, 'hp': 5000, 'mp': 0, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'hp'},
    '柳橙': {'id': 2010003, 'price': 95, 'wz_price': 50, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 50, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '藍色藥水': {'id': 2000003, 'price': 190, 'wz_price': 100, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 100, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '檸檬': {'id': 2010004, 'price': 294, 'wz_price': 155, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 150, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '沙拉': {'id': 2020000, 'price': 420, 'wz_price': 210, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 200, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '魚板(串)': {'id': 2022021, 'price': 550, 'wz_price': 225, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 250, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '活力藥水': {'id': 2000006, 'price': 589, 'wz_price': 310, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 300, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '魚板(盤)': {'id': 2022022, 'price': 1300, 'wz_price': 650, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 500, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '芭樂': {'id': 2022208, 'price': 1000, 'wz_price': 500, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 500, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '礦泉水': {'id': 2022000, 'price': 1567, 'wz_price': 825, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 800, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '紅毛丹': {'id': 2022209, 'price': 1600, 'wz_price': 800, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 800, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '火龍果': {'id': 2022210, 'price': 3200, 'wz_price': 1600, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 1600, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '紅豆刨冰': {'id': 2001002, 'price': 3800, 'wz_price': 2000, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 2000, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '榴槤': {'id': 2022211, 'price': 6400, 'wz_price': 3200, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 3200, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '清晨之露': {'id': 2020014, 'price': 7695, 'wz_price': 4050, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 4000, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '黃昏之露': {'id': 2020015, 'price': 9690, 'wz_price': 5100, 'market': False, 'trade_block': False, 'hp': 0, 'mp': 5000, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'mp'},
    '特殊藥水': {'id': 2000004, 'price': 24000, 'wz_price': 1000, 'market': True, 'trade_block': False, 'hp': 0, 'mp': 0, 'hp_pct': 50, 'mp_pct': 50, 'note': '', 'kind': 'both'},
    '超級藥水': {'id': 2000005, 'price': 35000, 'wz_price': 2500, 'market': True, 'trade_block': False, 'hp': 0, 'mp': 0, 'hp_pct': 100, 'mp_pct': 100, 'note': '', 'kind': 'both'},
    '蛋糕': {'id': 2020002, 'price': 304, 'wz_price': 160, 'market': False, 'trade_block': False, 'hp': 100, 'mp': 100, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'both'},
    '糰子': {'id': 2022014, 'price': 650, 'wz_price': 325, 'market': False, 'trade_block': False, 'hp': 200, 'mp': 200, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'both'},
    '三色糰子': {'id': 2022023, 'price': 1350, 'wz_price': 675, 'market': False, 'trade_block': False, 'hp': 400, 'mp': 400, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'both'},
    '西瓜': {'id': 2001000, 'price': 3034, 'wz_price': 1600, 'market': False, 'trade_block': False, 'hp': 1000, 'mp': 1000, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'both'},
    '巧克力': {'id': 2020028, 'price': 2850, 'wz_price': 1500, 'market': False, 'trade_block': False, 'hp': 1000, 'mp': 1000, 'hp_pct': 0, 'mp_pct': 0, 'note': '', 'kind': 'both'},
    '櫻桃派': {'id': 2022190, 'price': 3000, 'wz_price': 1500, 'market': False, 'trade_block': False, 'hp': 2000, 'mp': 2000, 'hp_pct': 0, 'mp_pct': 0, 'note': '附帶 8 分鐘內 +2 攻', 'kind': 'both'},
}
