# -*- coding: utf-8 -*-
"""
每日 5 词微信推送脚本（v2 · 美剧台词版）
- 从 words.json（9485 词，按使用频次降序）滚动取 5 个单词
- 每个词展示：词义 / 音标 / 例句（含中文翻译 + 美剧出处）
- 通过 PushPlus 推送到微信，末尾附打卡链接
"""
import os
import sys
import json
from datetime import date, datetime, timezone, timedelta
import requests

API = "https://www.pushplus.plus/send"
BEIJING_TZ = timezone(timedelta(hours=8))
BASE_DATE = date(2026, 12, 15)   # 起始基准日，可改成你正式开始使用的日期
WORDS_PER_DAY = 5

# 剧集名简写，让推送更紧凑
SHOW_SHORT = {
    "生活大爆炸": "生活大爆炸",
    "摩登家庭": "摩登家庭",
    "老友记": "老友记",
}

# 过滤：纯虚词（无学习价值）与明显的专有名词/人名
STOP_WORDS = {
    "i", "you", "be", "the", "a", "an", "to", "it", "of", "and", "that", "in", "is",
    "was", "he", "she", "we", "they", "me", "him", "her", "us", "them", "my", "your",
    "his", "its", "our", "their", "this", "these", "those", "am", "are", "were", "do",
    "does", "did", "have", "has", "had", "for", "on", "with", "as", "at", "by", "from",
    "or", "but", "if", "so", "not", "no", "yes", "there", "here", "what", "which",
    "who", "whom", "how", "when", "where", "why", "all", "any", "some", "one", "two",
    "will", "would", "can", "could", "should", "may", "might", "must", "shall", "than",
    "then", "now", "up", "down", "out", "about", "over", "just", "like", "well", "ok",
    "okay", "yeah", "get", "got", "go", "going", "one's", "s", "t", "ve", "re", "ll", "d",
}
# 词义里出现这些标记，多为剧名/人名/专名，跳过
PROPER_HINT = ("男子名", "女子名", "人名", "地名", "姓氏", "（美）", "(美)", "公司", "品牌")


def is_learnable(w):
    """是否值得作为每日学习词"""
    word = w.get("word", "").strip().lower()
    if not word or len(word) < 3 or word in STOP_WORDS:
        return False
    if word.isdigit():
        return False
    meaning = w.get("meaning", "")
    if any(h in meaning for h in PROPER_HINT):
        return False
    # 首字母大写且中文释义含"名"的，大概率是专名
    if w.get("word", "")[:1].isupper() and "名" in meaning:
        return False
    return True


def load_learnable(path="words.json"):
    with open(path, encoding="utf-8") as f:
        words = json.load(f)
    return [w for w in words if is_learnable(w)]


def pick_words(words, today):
    """按距基准日的天数滚动取词，保证每天 5 个新词、按顺序循环"""
    days = (today - BASE_DATE).days
    if days < 0:
        days = 0
    start = (days * WORDS_PER_DAY) % len(words)
    picked = [words[(start + i) % len(words)] for i in range(WORDS_PER_DAY)]
    return picked


def fmt_source(src):
    """格式化出处：生活大爆炸 S01E01"""
    if not src:
        return ""
    show = SHOW_SHORT.get(src.get("show"), src.get("show", ""))
    s = src.get("season")
    e = src.get("episode")
    if s is not None and e is not None:
        return f"{show} S{s:02d}E{e:02d}"
    return show


def build_markdown(picked, today, checkin_url):
    weekday = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][today.weekday()]
    lines = [f"## 每日 5 词 · {today.strftime('%m月%d日')} {weekday}", ""]
    for i, w in enumerate(picked, 1):
        lines.append(f"**{i}. {w['word']}**  {w.get('phonetic','')}")
        meaning = w.get("meaning", "")
        if meaning:
            lines.append(f"- 词义：{meaning}")
        # 展示带出处的例句，最多 2 条
        examples = w.get("examples", [])
        shown = 0
        for ex in examples:
            en = ex.get("en", "").strip()
            if not en:
                continue
            zh = ex.get("zh", "").strip()
            srcs = ex.get("sources", [])
            src_txt = " / ".join(fmt_source(s) for s in srcs[:2] if s)
            tag = f"（{src_txt}）" if src_txt else ""
            lines.append(f"- 例句：{en}{tag}")
            if zh:
                lines.append(f"  译：{zh}")
            shown += 1
            if shown >= 2:
                break
        lines.append("")
    if checkin_url:
        lines.append("---")
        lines.append(f"[✅ 学完了？点此打卡]({checkin_url})")
    return "\n".join(lines)


def main():
    token = os.environ.get("PUSHPLUS_TOKEN", "").strip()
    if not token:
        print("ERROR: 未设置 PUSHPLUS_TOKEN")
        sys.exit(1)
    checkin_url = os.environ.get("CHECKIN_URL", "").strip()

    today = datetime.now(BEIJING_TZ).date()
    words = load_learnable("words.json")

    picked = pick_words(words, today)
    content = build_markdown(picked, today, checkin_url)
    payload = {
        "token": token,
        "title": f"每日5词 {today.strftime('%m-%d')}",
        "content": content,
        "template": "markdown",
    }
    resp = requests.post(API, json=payload, timeout=30)
    result = resp.json()
    if result.get("code") == 200:
        print(f"推送成功：{len(picked)} 个单词")
        print(content)
    else:
        print(f"推送失败 code={result.get('code')} msg={result.get('msg')}")
        sys.exit(1)

    # 心跳：写一个时间戳文件，供 workflow 提交，避免仓库 60 天无活动被停用定时任务
    with open("last_run.txt", "w", encoding="utf-8") as f:
        f.write(datetime.now(BEIJING_TZ).strftime("%Y-%m-%d %H:%M:%S"))


if __name__ == "__main__":
    main()
