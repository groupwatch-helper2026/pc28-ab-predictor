import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession

async def main():
    print("Telegram 独立登录 Session 生成器")

    api_id = int(input("请输入 API_ID: "))
    api_hash = input("请输入 API_HASH: ").strip()
    phone = input("请输入 Telegram 手机号码（带国家区号）: ").strip()

    client = TelegramClient(
        StringSession(),
        api_id,
        api_hash
    )

    await client.start(phone=phone)

    session = StringSession.save(client.session)

    print("\n登录成功！")
    print("下面是独立 Session，请妥善保密：")
    print(session)

    await client.disconnect()

asyncio.run(main())
