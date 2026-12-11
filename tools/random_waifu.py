import aiohttp
import asyncio
import random
import logging


logging.basicConfig(filename='/home/galmed/lisorybka_bot/logs/bot.log', level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')


async def search_waifu(IsNsfw=False):
    url = 'https://waifu-api-031n.onrender.com/images'
    is_nsfw = IsNsfw or random.randint(0, 10) >= 9
    params = {
        'Height': '>=500',
        'IsNsfw': 'True' if is_nsfw else 'False',
        'IsAnimated': 'False',
        'PageSize': 1,
        'OrderBy': 'Random',
    }

    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, params=params) as response:
                response.raise_for_status()
                data = await response.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        logging.info(f'Помилка при виконанні запиту: {e}')
        return None

    if not isinstance(data, dict):
        return None

    items = data.get('items')
    if not isinstance(items, list) or not items or not isinstance(items[0], dict):
        return None

    image_url = items[0].get('url')
    return image_url if isinstance(image_url, str) and image_url else None


async def waifu(IsNsfw=False):
    result = await search_waifu(IsNsfw)

    if result:
        logging.info(result)
        return result
    else:
        logging.info('Не вдалося здійснити запит.')
        return None


if __name__ == "__main__":
    asyncio.run(waifu())
