import logging
import yt_dlp
import os
import re
import json
import http.cookiejar
import requests

logging.basicConfig(filename='/home/galmed/lisorybka_bot/logs/bot.log', level=logging.INFO,
                    format='%(asctime)s - %(levelname)s - %(message)s')

BASE_DIR = "/home/galmed/lisorybka_bot"
COOKIES_FILE = os.path.join(BASE_DIR, "cookies.txt")

# Заголовки, що імітують справжній браузер (важливо для обходу перевірки на бота)
BROWSER_HEADERS = {
    'User-Agent': ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                   'AppleWebKit/537.36 (KHTML, like Gecko) '
                   'Chrome/120.0.0.0 Safari/537.36'),
    'Accept-Language': 'en-US,en;q=0.9',
}


def _build_session():
    """Створює requests-сесію з cookies з файлу (якщо він є)."""
    session = requests.Session()
    session.headers.update(BROWSER_HEADERS)

    if os.path.exists(COOKIES_FILE):
        try:
            cookie_jar = http.cookiejar.MozillaCookieJar(COOKIES_FILE)
            cookie_jar.load(ignore_discard=True, ignore_expires=True)
            session.cookies = cookie_jar
            logging.info(f"Cookies завантажено з {COOKIES_FILE}")
        except Exception as e:
            logging.error(f"Не вдалося завантажити cookies: {e}")
    else:
        logging.warning(f"Файл cookies не знайдено: {COOKIES_FILE}")

    return session

def download_tiktok_media(video_url):
    """
    Завантаження медіа з TikTok (відео або фото-слайдшоу).
    ...
    """
    if '/vt.' in video_url:
        video_url = video_url.replace('/vt.', '/vm.')

    session = _build_session()

    # СПЕРШУ розгортаємо коротке посилання у повний URL
    full_url = _resolve_url(video_url, session)
    logging.info(f"Розгорнуте посилання TikTok: {full_url}")

    # ТЕПЕР перевіряємо тип поста за повним URL
    if '/photo/' in full_url:
        result = _download_photos_from_page(full_url, session)
        if result:
            return result
        logging.warning("Не вдалося дістати фото зі сторінки, пробую через yt-dlp")

    return _download_video(full_url)


def _resolve_url(video_url, session):
    """Розгортає короткі посилання (vm.tiktok.com / vt.tiktok.com) у повний URL."""
    try:
        response = session.get(video_url, allow_redirects=True, timeout=30)
        return response.url
    except Exception as e:
        logging.error(f"Не вдалося розгорнути посилання {video_url}: {e}")
        return video_url


def _download_photos_from_page(full_url, session):
    """
    Витягує зображення зі сторінки TikTok фотопоста та завантажує їх.
    """
    try:
        response = session.get(full_url, timeout=30)
        response.raise_for_status()
        html = response.text
        logging.info(f"Сторінку TikTok завантажено, розмір HTML: {len(html)} символів")
    except Exception as e:
        logging.error(f"Помилка при завантаженні сторінки TikTok: {e}")
        return None

    image_urls = _extract_image_urls_from_html(html)
    logging.info(f"Знайдено зображень: {len(image_urls)}")

    if not image_urls:
        logging.error("Не знайдено зображень на сторінці TikTok")
        return None

    return _download_photos(image_urls, session)


def _extract_image_urls_from_html(html):
    """
    Дістає прямі посилання на зображення зі вбудованого JSON сторінки TikTok.
    """
    # TikTok зберігає дані поста у цьому script-тегу
    match = re.search(
        r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>',
        html, re.DOTALL
    )
    if not match:
        logging.error("Не знайдено блок даних __UNIVERSAL_DATA_FOR_REHYDRATION__ "
                      "(імовірно, TikTok віддав сторінку з перевіркою на бота)")
        return _fallback_extract_images(html)

    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as e:
        logging.error(f"Помилка розбору JSON зі сторінки TikTok: {e}")
        return _fallback_extract_images(html)

    # Рекурсивно шукаємо блок зі зображеннями будь-де в JSON,
    # бо TikTok часто змінює шлях до itemStruct
    image_post = _find_image_post(data)

    if not image_post:
        logging.error("У JSON не знайдено imagePost/image_post_info. "
                      "Пробую запасний пошук по HTML.")
        return _fallback_extract_images(html)

    image_urls = _extract_urls_from_image_post(image_post)

    if not image_urls:
        logging.error("imagePost знайдено, але список зображень порожній. "
                      "Пробую запасний пошук по HTML.")
        return _fallback_extract_images(html)

    return image_urls


def _find_image_post(obj):
    """
    Рекурсивно шукає у структурі JSON ключ 'imagePost' або 'image_post_info'.
    Повертає знайдений об'єкт або None.
    """
    if isinstance(obj, dict):
        for key in ('imagePost', 'image_post_info'):
            if key in obj and obj[key]:
                return obj[key]
        for value in obj.values():
            found = _find_image_post(value)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_image_post(item)
            if found:
                return found
    return None


def _extract_urls_from_image_post(image_post):
    """Дістає URL зображень з об'єкта imagePost / image_post_info."""
    image_urls = []
    for img in image_post.get('images', []):
        # camelCase: imageURL.urlList   |   snake_case: display_image.url_list
        url_list = (
            img.get('imageURL', {}).get('urlList')
            or img.get('display_image', {}).get('url_list')
            or []
        )
        if url_list:
            image_urls.append(url_list[-1])
    return image_urls


def _fallback_extract_images(html):
    """
    Запасний спосіб: шукаємо посилання на зображення слайдшоу прямо в HTML
    за характерним шаблоном CDN TikTok (tiktokcdn).
    """
    # Прямі посилання на картинки слайдшоу TikTok зазвичай містять
    # 'tiktokcdn' та параметри з розмірами зображення
    candidates = re.findall(
        r'https://[^"\\\s]*?tiktokcdn[^"\\\s]*?\.(?:jpeg|jpg|webp)[^"\\\s]*',
        html
    )

    # Прибираємо дублікати, зберігаючи порядок
    seen = set()
    image_urls = []
    for url in candidates:
        clean_url = url.replace('\\u002F', '/')
        if clean_url not in seen:
            seen.add(clean_url)
            image_urls.append(clean_url)

    if image_urls:
        logging.info(f"Запасний пошук знайшов {len(image_urls)} зображень у HTML")

    return image_urls


def _download_photos(image_urls, session):
    """Завантажує список зображень локально та повертає шляхи."""
    paths = []

    for index, url in enumerate(image_urls):
        save_path = os.path.join(BASE_DIR, f"tiktok_photo_{index}.jpg")
        try:
            response = session.get(url, timeout=30)
            response.raise_for_status()
            with open(save_path, "wb") as f:
                f.write(response.content)
            paths.append(save_path)
        except Exception as e:
            logging.error(f"Помилка при завантаженні зображення {url}: {e}")

    if not paths:
        return None

    logging.info(f"Завантажено {len(paths)} фото з TikTok")
    return {'type': 'photo', 'paths': paths}


def _download_video(video_url):
    """Завантажує відео TikTok за допомогою yt-dlp."""
    save_path = os.path.join(BASE_DIR, "video.mp4")

    ydl_opts = {
        'format': 'mp4',
        'outtmpl': save_path,
        'http_headers': BROWSER_HEADERS,
    }

    # Додаємо cookies, якщо файл існує (обхід перевірки на бота)
    if os.path.exists(COOKIES_FILE):
        ydl_opts['cookiefile'] = COOKIES_FILE

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([video_url])
        logging.info(f"Відео успішно завантажено: {save_path}")
        return {'type': 'video', 'path': save_path}
    except Exception as e:
        logging.error(f"Помилка при завантаженні відео: {e}")
        return None


# Приклад використання
if __name__ == "__main__":
    print(download_tiktok_media("https://www.tiktok.com/@turbo_ua/photo/7646072144647998742"))