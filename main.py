#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
PC28 A/B 独立预测程序
只读取开奖，不下注。
"""

import asyncio
import json
import logging
import os
import re
from collections import Counter
from pathlib import Path

from telethon import TelegramClient, events
from telethon.sessions import StringSession


# ================= 配置 =================

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
SESSION = os.environ["ABC_TELEGRAM_SESSION"]

CHANNEL = os.getenv("RESULT_CHANNEL", "pc28")

DATA_FILE = Path("abc_history.json")

WINDOW = 100
MIN_HISTORY = 20

BET_AMOUNT = 100
ODDS = 9.98

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

client = TelegramClient(
    StringSession(SESSION),
    API_ID,
    API_HASH
)

lock = asyncio.Lock()


# ================= 数据读取 =================

def load_state():
    if not DATA_FILE.exists():
        return {
            "results": {},
            "sent": []
        }

    try:
        with DATA_FILE.open("r", encoding="utf-8") as f:
            data = json.load(f)

        return {
            "results": data.get("results", {}),
            "sent": data.get("sent", [])
        }

    except Exception:
        logging.exception("历史数据读取失败")
        raise


def save_state(state):
    temp = DATA_FILE.with_suffix(".tmp")

    with temp.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    temp.replace(DATA_FILE)


state = load_state()


# ================= 开奖解析 =================

RESULT_PATTERN = re.compile(
    r"(\d{6,})\s*期[\s\S]{0,150}?"
    r"(\d)\s*\+\s*(\d)\s*\+\s*(\d)\s*="
)


def parse_result(message):
    match = RESULT_PATTERN.search(message or "")

    if not match:
        return None

    issue = match.group(1)

    return {
        "issue": issue,
        "a": int(match.group(2)),
        "b": int(match.group(3)),
        "c": int(match.group(4))
    }


# ================= 预测模型 =================

def predict_digit(history, key):
    """
    使用最近100期频率。
    如果频率相同，优先选择最近出现的数字。
    """

    recent = history[-WINDOW:]

    values = [item[key] for item in recent]

    counts = Counter(values)

    latest_position = {}

    for index, value in enumerate(values):
        latest_position[value] = index

    return max(
        counts,
        key=lambda digit: (
            counts[digit],
            latest_position[digit]
        )
    )


def make_prediction(history, target_issue):
    if len(history) < MIN_HISTORY:
        return None

    return {
        "issue": target_issue,
        "a": predict_digit(history, "a"),
        "b": predict_digit(history, "b")
    }


# ================= 盈亏统计 =================

def calculate_stats(results, predictions):

    stats = {
        "A": {"count": 0, "hits": 0, "stake": 0, "profit": 0},
        "B": {"count": 0, "hits": 0, "stake": 0, "profit": 0}
    }

    for issue, prediction in predictions.items():

        result = results.get(issue)

        if result is None:
            continue

        for name, key in (("A", "a"), ("B", "b")):

            item = stats[name]

            item["count"] += 1
            item["stake"] += BET_AMOUNT

            if prediction[key] == result[key]:
                item["hits"] += 1

                # 赔率9.98倍，按返还包含本金计算
                item["profit"] += (
                    BET_AMOUNT * (ODDS - 1)
                )

            else:
                item["profit"] -= BET_AMOUNT

    for item in stats.values():

        item["misses"] = item["count"] - item["hits"]

        item["accuracy"] = (
            item["hits"] / item["count"] * 100
            if item["count"] else 0
        )

        item["return"] = item["stake"] + item["profit"]

    return stats


# ================= 重建预测记录 =================

def rebuild():

    results = state["results"]

    ordered = sorted(
        results.values(),
        key=lambda item: int(item["issue"])
    )

    predictions = {}
    history = []

    for result in ordered:

        prediction = make_prediction(
            history,
            result["issue"]
        )

        if prediction:
            predictions[result["issue"]] = prediction

        history.append(result)

    next_prediction = None

    if ordered:
        next_issue = str(int(ordered[-1]["issue"]) + 1)

        next_prediction = make_prediction(
            history,
            next_issue
        )

    return ordered, predictions, next_prediction


# ================= 发送预测 =================

async def send_prediction(prediction, stats):

    issue = prediction["issue"]

    message = (
        f"📊 PC28 A/B 下一期预测\n\n"
        f"预测期号：{issue}\n\n"
        f"A：{prediction['a']}\n"
        f"B：{prediction['b']}\n\n"
        f"模拟投注：A、B 各 {BET_AMOUNT}\n"
        f"赔率：{ODDS} 倍\n"
        f"本期模拟投入：{BET_AMOUNT * 2}\n\n"
        f"📈 历史模拟统计\n"
        f"A 命中率：{stats['A']['accuracy']:.2f}%\n"
        f"A 净盈亏：{stats['A']['profit']:.2f}\n"
        f"B 命中率：{stats['B']['accuracy']:.2f}%\n"
        f"B 净盈亏：{stats['B']['profit']:.2f}\n\n"
        f"合计模拟净盈亏："
        f"{stats['A']['profit'] + stats['B']['profit']:.2f}\n\n"
        f"⚠️ 仅为数字分析和模拟统计，不是真实投注。"
    )

    await client.send_message("me", message)

    logging.info("预测已发送：%s", issue)


# ================= 处理开奖 =================

async def process_result(result):

    async with lock:

        issue = result["issue"]

        old = state["results"].get(issue)

        if old == result:
            return

        state["results"][issue] = result

        ordered, predictions, next_prediction = rebuild()

        save_state(state)

        logging.info(
            "收到开奖：%s | A=%s B=%s C=%s",
            issue,
            result["a"],
            result["b"],
            result["c"]
        )

        if issue in predictions:

            prediction = predictions[issue]

            logging.info(
                "本期核对：A预测%s实际%s；B预测%s实际%s",
                prediction["a"],
                result["a"],
                prediction["b"],
                result["b"]
            )

        stats = calculate_stats(
            state["results"],
            predictions
        )

        logging.info(
            "累计模拟盈亏：%.2f",
            stats["A"]["profit"] + stats["B"]["profit"]
        )

        if next_prediction:

            next_issue = next_prediction["issue"]

            if next_issue not in state["sent"]:

                await send_prediction(
                    next_prediction,
                    stats
                )

                state["sent"].append(next_issue)
                save_state(state)


# ================= 启动历史同步 =================

async def sync_history():

    logging.info("开始读取 PC28 历史开奖")

    count = 0

    async for message in client.iter_messages(
        CHANNEL,
        limit=5000,
        reverse=True
    ):

        result = parse_result(message.message)

        if result:

            issue = result["issue"]

            old = state["results"].get(issue)

            if old != result:
                state["results"][issue] = result
                count += 1

    save_state(state)

    logging.info("历史同步完成，新增或更新 %s 期", count)


# ================= 实时监听 =================

@client.on(events.NewMessage(chats=CHANNEL))
async def on_new_message(event):

    result = parse_result(event.raw_text)

    if not result:
        return

    await process_result(result)


# ================= 主程序 =================

async def main():

    logging.info("PC28 A/B 独立预测程序启动")

    await client.start()

    me = await client.get_me()

    logging.info(
        "Telegram 登录成功，账号：%s",
        me.username or me.id
    )

    await sync_history()

    ordered, predictions, next_prediction = rebuild()

    stats = calculate_stats(
        state["results"],
        predictions
    )

    if next_prediction:

        next_issue = next_prediction["issue"]

        if next_issue not in state["sent"]:

            await send_prediction(
                next_prediction,
                stats
            )

            state["sent"].append(next_issue)
            save_state(state)

    logging.info("实时监听频道：%s", CHANNEL)

    await client.run_until_disconnected()


if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        logging.info("程序停止")

    except Exception:
        logging.exception("程序异常退出")
        raise
