# 公司估值平台

这是一个覆盖 A 股和港股的公司估值平台原型。主要公开数据源包括：

- 腾讯财经：实时行情、PE、PB、市值、换手率
- Fuyao / 新浪财经：A 股利润表、资产负债表、现金流量表
- 东方财富：港股财务三表、公司资料
- 香港交易所披露易：港股年报、中报和公告原文

`vendor/a-stock-data-SKILL.md` 保存了 `simonlin1212/a-stock-data` 的接口说明，作为后续扩展参考。

## 运行

```powershell
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开：

```text
http://127.0.0.1:8000
```

## AI 解读配置

AI 解读是可选功能。未配置密钥时，页面会正常运行，只是不生成 AI 解读。

```powershell
$env:AI_API_KEY="你的接口密钥"
$env:AI_MODEL="gpt-4o-mini"
$env:AI_SUBJECTIVE_MODEL="deepseek-v4-pro"
$env:FUYAO_API_KEY="你的福耀API Key"
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

如果使用 OpenAI 兼容接口，可以额外配置：

```powershell
$env:AI_BASE_URL="https://你的服务地址/v1"
$env:AI_MODEL="你的模型名"
$env:AI_SUBJECTIVE_MODEL="最终主观评分使用的更强模型名"
```

## 当前能力

- 支持 6 位 A 股代码，以及 `00700`、`HK00700`、`00700.HK` 等港股代码
- 展示当前价格、涨跌幅、PE TTM、PB、市值
- 拉取最近财报三表
- 按公司类型进行 10 分制评分
- 增长能力使用多年 CAGR 和正增长稳定性
- 护城河代理使用多年平均毛利率/净利率、最新年报 ROE、多年现金利润比
- 前台只读本地缓存，后台定时刷新外部数据源

## 后续扩展

- 接入同花顺一致预期 EPS，计算前向 PE 和 PEG
- 接入东方财富研报，展示机构预测和评级
- 增加公告、解禁、分红、股东户数等风险模块
- 加数据库缓存，降低外部接口压力
