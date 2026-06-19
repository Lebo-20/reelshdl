import os
import asyncio
import logging
import shutil
import tempfile
import random
from telethon import TelegramClient, events, Button
from dotenv import load_dotenv

load_dotenv()

# Local imports
from api import (
    get_drama_detail, get_all_episodes, get_latest_dramas,
    get_latest_idramas, get_idrama_detail, get_idrama_all_episodes,
    search_dramas, get_trending_dramas, get_popular_dramas, get_latest_list
)
from downloader import download_all_episodes
from merge import merge_episodes
from uploader import upload_drama

# Configuration (Use environment variables or replace these directly)
API_ID = int(os.environ.get("API_ID", "0"))
API_HASH = os.environ.get("API_HASH", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
AUTO_CHANNEL = int(os.environ.get("AUTO_CHANNEL", ADMIN_ID)) # Default post to admin
BACKUP_CHANNEL = int(os.environ.get("BACKUP_CHANNEL", 0)) # New backup channel
PROCESSED_FILE = "processed.json"

# Initialize state
def load_processed():
    if os.path.exists(PROCESSED_FILE):
        import json
        try:
            with open(PROCESSED_FILE, "r") as f:
                return set(json.load(f))
        except: return set()
    return set()

def save_processed(data):
    import json
    with open(PROCESSED_FILE, "w") as f:
        json.dump(list(data), f)

processed_ids = load_processed()

# Global set to avoid processing same titles in one session
processed_titles = set()

# Initialize logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# Initialize Bot State
class BotState:
    is_auto_running = True
    is_processing = False

# Initialize client
client = TelegramClient('dramabox_bot', API_ID, API_HASH).start(bot_token=BOT_TOKEN)

def get_panel_buttons():
    status_text = "🟢 RUNNING" if BotState.is_auto_running else "🔴 STOPPED"
    return [
        [Button.inline("▶️ Start Auto", b"start_auto"), Button.inline("⏹ Stop Auto", b"stop_auto")],
        [Button.inline(f"📊 Status: {status_text}", b"status")]
    ]

@client.on(events.NewMessage(pattern='/update'))
async def update_bot(event):
    if event.sender_id != ADMIN_ID:
        return
    import subprocess
    import sys
    
    status_msg = await event.reply("🔄 Menarik pembaruan dari GitHub...")
    try:
        # Run git pull
        result = subprocess.run(["git", "pull", "origin", "main"], capture_output=True, text=True)
        await status_msg.edit(f"✅ Repositori berhasil di-pull:\n```\n{result.stdout}\n```\n\nSedang memulai ulang sistem (Restarting)...")
        
        # Free session lock before restarting
        await client.disconnect()
        
        # Restart the script forcefully
        os.execv(sys.executable, [sys.executable] + sys.argv)
    except Exception as e:
        await status_msg.edit(f"❌ Gagal melakukan update: {e}")

@client.on(events.NewMessage(pattern='/panel'))
async def panel(event):
    if event.chat_id != ADMIN_ID:
        return
    await event.reply("🎛 **Dramabox Control Panel**", buttons=get_panel_buttons())

@client.on(events.CallbackQuery())
async def panel_callback(event):
    if event.sender_id != ADMIN_ID:
        return
        
    data = event.data
    
    try:
        if data == b"start_auto":
            BotState.is_auto_running = True
            await event.answer("Auto-mode started!")
            await event.edit("🎛 **Dramabox Control Panel**", buttons=get_panel_buttons())
        elif data == b"stop_auto":
            BotState.is_auto_running = False
            await event.answer("Auto-mode stopped!")
            await event.edit("🎛 **Dramabox Control Panel**", buttons=get_panel_buttons())
        elif data == b"status":
            await event.answer(f"Status: {'Running' if BotState.is_auto_running else 'Stopped'}")
            await event.edit("🎛 **Dramabox Control Panel**", buttons=get_panel_buttons())
        elif data.startswith(b"search_"):
            parts = data.decode().split("_")
            if len(parts) >= 3:
                page = int(parts[1])
                keyword = "_".join(parts[2:])
                await show_search_results(event, keyword, page=page)
            return
    except Exception as e:
        if "message is not modified" in str(e).lower() or "Message string and reply markup" in str(e):
            pass # Ignore if button is already in that state
        else:
            logger.error(f"Callback error: {e}")

@client.on(events.NewMessage(pattern='/start'))
async def start(event):
    await event.reply("Welcome to Dramabox Downloader Bot! 🎉\n\nGunakan perintah `/download {bookId}` atau `/cari {judul}` untuk mulai.")

@client.on(events.NewMessage(pattern=r'/cari (.+)'))
async def on_search(event):
    if event.chat_id != ADMIN_ID:
        return
        
    query = event.pattern_match.group(1).strip()
    
    # Check if input is a bookId (numeric or alphanumeric length > 20)
    if query.isdigit() or (len(query) >= 20 and query.isalnum()):
        status_msg = await event.reply(f"🔍 Mengecek ID `{query}`...")
        detail = await get_drama_detail(query)
        if detail:
            title = detail.get("title") or detail.get("bookName") or detail.get("name") or "Unknown"
            book_id = str(detail.get("bookId") or detail.get("id") or detail.get("bookid", query))
            msg = f"✅ **ID Cocok!**\n🎬 **{title}**\n🆔 `{book_id}`\n\nGunakan `/download {book_id}` untuk mengunduh."
            await status_msg.edit(msg)
            return
        else:
            await status_msg.delete()

    # Regular search - but clean it up first
    cleaned_query = query.replace(",", " ").replace(".", " ").replace("!", "").replace("?", "")
    # Use first few words if it's very long
    keywords = cleaned_query.split()
    if len(keywords) > 4:
        cleaned_query = " ".join(keywords[:3])

    await show_search_results(event, cleaned_query, orig_query=query, page=1)

async def show_search_results(event, keyword, orig_query=None, page=1):
    status_text = f"🔍 Mencari `{keyword}` (Halaman {page})..."
    
    # Fetch results
    results = await search_dramas(keyword, pages=page)
    
    if not results:
        msg = f"❌ Tidak ditemukan hasil untuk `{keyword}` di halaman {page}."
        if orig_query and keyword != orig_query:
            msg += f"\n\n(Pencarian disederhanakan dari: `{orig_query}`)"
        
        # If it was a reply to callback, edit; else reply
        if hasattr(event, 'answer'):
            await event.edit(msg)
        else:
            await event.reply(msg)
        return
        
    text = f"**Hasil Pencarian untuk:** `{keyword}`\n📄 Halaman: **{page}**\n\n"
    for idx, d in enumerate(results[:15], 1):
        book_id = str(d.get("bookId") or d.get("id") or d.get("bookid", ""))
        title = d.get("title") or d.get("bookName") or d.get("name") or "Unknown"
        status = "✅" if book_id in processed_ids else "☑️"
        text += f"{idx}. {status} **{title}**\n   └ ID: `{book_id}`\n"
        
    text += "\nKeterangan: ✅ Downloaded | ☑️ Belum"
    text += "\nGunakan `/download <ID>` untuk mengunduh."
    
    # Pagination buttons
    buttons = []
    nav_row = []
    
    if page > 1:
        nav_row.append(Button.inline("⬅️ Prev", f"search_{page-1}_{keyword}".encode()))
    
    nav_row.append(Button.inline(f"📍 {page}", b"ignore"))
    
    # Show 'Next' if we have enough results (assuming 20 results means there's a next page)
    if len(results) >= 10:
        nav_row.append(Button.inline("Next ➡️", f"search_{page+1}_{keyword}".encode()))
        
    if nav_row:
        buttons.append(nav_row)
        
    # Quick page jumps (1 2 3 4)
    jumps = []
    for p in range(1, 5):
        if p != page:
            jumps.append(Button.inline(str(p), f"search_{p}_{keyword}".encode()))
    if jumps:
        buttons.append(jumps)
        
    if hasattr(event, 'edit'):
        await event.edit(text, buttons=buttons if buttons else None)
    else:
        await event.reply(text, buttons=buttons if buttons else None)

@client.on(events.NewMessage(pattern=r'/details (\w+)'))
async def on_details(event):
    if event.chat_id != ADMIN_ID:
        return
        
    book_id = event.pattern_match.group(1)
    status_msg = await event.reply(f"🔍 Mengambil detail untuk `{book_id}`...")
    
    # 1. Fetch detail
    detail = await get_drama_detail(book_id)
    if not detail:
        await status_msg.edit(f"❌ Gagal mendapatkan detail untuk `{book_id}`.")
        return
        
    # 2. Fetch episodes for count
    episodes = await get_all_episodes(book_id)
    
    title = detail.get("title") or detail.get("bookName") or detail.get("name") or detail.get("desc") or "Unknown Title"
    description = detail.get("intro") or detail.get("introduction") or detail.get("description") or "No description available."
    poster = detail.get("cover") or detail.get("coverWap") or detail.get("poster") or ""
    views = detail.get("views") or "N/A"
    ep_count = len(episodes) if episodes else "Unknown"
    
    text = f"🎬 **DETAIL DRAMA**\n\n"
    text += f"📌 **Judul:** {title}\n"
    text += f"🆔 **ID:** `{book_id}`\n"
    text += f"📽 **Total Episode:** {ep_count}\n"
    text += f"👁 **Views:** {views}\n\n"
    text += f"📝 **Sinopsis:**\n{description[:800]}...\n\n"
    text += f"Gunakan `/download {book_id}` untuk mengunduh."
    
    if poster and poster.startswith('http'):
        await event.reply(text, file=poster)
        await status_msg.delete()
    else:
        await status_msg.edit(text)

@client.on(events.NewMessage(pattern=r'/download (\w+)'))
async def on_download(event):
    chat_id = event.chat_id
    
    # Check admin
    if chat_id != ADMIN_ID:
        await event.reply("❌ Maaf, perintah ini hanya untuk admin.")
        return
        
    if BotState.is_processing:
        await event.reply("⚠️ Sedang memproses drama lain. Tunggu hingga selesai (Anti bentrok).")
        return
        
    book_id = event.pattern_match.group(1)
    
    # 1. Fetch data
    detail = await get_drama_detail(book_id)
    if not detail:
        await event.reply(f"❌ Gagal mendapatkan detail drama `{book_id}`.")
        return
        
    episodes = await get_all_episodes(book_id)
    if not episodes:
        await event.reply(f"❌ Drama `{book_id}` tidak memiliki episode.")
        return
    title = detail.get("title") or detail.get("bookName") or detail.get("name") or f"Drama_{book_id}"
    description = detail.get("intro") or detail.get("introduction") or detail.get("description") or "No description available."
    poster = detail.get("cover") or detail.get("coverWap") or detail.get("poster") or "" # URL for poster
    
    status_msg = await event.reply(f"🎬 Drama: **{title}**\n📽 Total Episodes: {len(episodes)}\n\n⏳ Sedang mendownload dan memproses...")
    
    BotState.is_processing = True
    processed_ids.add(book_id)
    save_processed(processed_ids)
    
    await process_drama_full(book_id, chat_id, status_msg)
    BotState.is_processing = False

async def process_drama_full(book_id, chat_id, status_msg=None, source="microdrama"):
    """Refactored logic to be reusable for auto-mode and support multiple API sources."""
    if source == "idrama":
        detail = await get_idrama_detail(book_id)
        episodes = await get_idrama_all_episodes(book_id)
    else:
        detail = await get_drama_detail(book_id)
        episodes = await get_all_episodes(book_id)
    
    if not detail or not episodes:
        if status_msg: await status_msg.edit(f"❌ Detail atau Episode `{book_id}` ({source}) tidak ditemukan.")
        return False

    title = detail.get("title") or detail.get("bookName") or detail.get("name") or f"Drama_{book_id}"
    description = detail.get("intro") or detail.get("introduction") or detail.get("description") or "No description available."
    poster = detail.get("cover") or detail.get("coverWap") or detail.get("poster") or ""
    
    # 2. Setup temp directory
    temp_dir = tempfile.mkdtemp(prefix=f"dramabox_{book_id}_")
    video_dir = os.path.join(temp_dir, "episodes")
    os.makedirs(video_dir, exist_ok=True)
    
    try:
        if status_msg: await status_msg.edit(f"🎬 Processing **{title}**...")
        
        # 3. Download
        success = await download_all_episodes(episodes, video_dir)
        if not success:
            if status_msg: await status_msg.edit("❌ Download Gagal.")
            return False

        # 4. Merge
        output_video_path = os.path.join(temp_dir, f"{title}.mp4")
        merge_success = merge_episodes(video_dir, output_video_path)
        if not merge_success:
            if status_msg: await status_msg.edit("❌ Merge Gagal.")
            return False

        # 5. Upload to main channel
        upload_success = await upload_drama(
            client, chat_id, 
            title, description, 
            poster, output_video_path
        )
        
        # 6. Upload to backup channel (Optional)
        if BACKUP_CHANNEL != 0:
            logger.info(f"📤 Uploading backup for {title} to {BACKUP_CHANNEL}...")
            await upload_drama(
                client, BACKUP_CHANNEL, 
                title, description, 
                poster, output_video_path
            )
        
        if upload_success:
            if status_msg: await status_msg.delete()
            return True
        else:
            if status_msg: await status_msg.edit("❌ Upload Gagal.")
            return False
            
    except Exception as e:
        logger.error(f"Error processing {book_id}: {e}")
        if status_msg: await status_msg.edit(f"❌ Error: {e}")
        return False
    finally:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)

async def auto_mode_loop():
    """Loop to find and process new dramas automatically with multiple API fallbacks."""
    global processed_ids
    
    logger.info("🚀 Full Auto-Mode Started.")
    
    # Run immediately on startup
    is_initial_run = True
    
    while True:
        if not BotState.is_auto_running:
            await asyncio.sleep(5)
            continue
            
        try:
            interval = 5 if is_initial_run else 120 # Check every 15 mins after first run
            logger.info(f"🔍 Scanning for new dramas (Next scan in {interval}m)...")
            
            # --- SOURCE 1: Trending ---
            logger.info("🔍 Scanning Source: TRENDING...")
            api_trending = await get_trending_dramas() or []
            new_trending = []
            for d in reversed(api_trending):
                book_id = str(d.get("bookId") or d.get("id") or d.get("bookid", ""))
                if book_id and book_id not in processed_ids:
                    if d not in new_trending:
                        new_trending.append(d)
            
            # --- SOURCE 2: Populer ---
            logger.info("🔍 Scanning Source: POPULER...")
            api_popular = await get_popular_dramas() or []
            new_popular = []
            for d in reversed(api_popular):
                book_id = str(d.get("bookId") or d.get("id") or d.get("bookid", ""))
                if book_id and book_id not in processed_ids:
                    if d not in new_popular:
                        new_popular.append(d)

            # --- SOURCE 3: Terbaru ---
            logger.info("🔍 Scanning Source: TERBARU...")
            api_latest = await get_latest_list() or []
            new_latest = []
            for d in reversed(api_latest):
                book_id = str(d.get("bookId") or d.get("id") or d.get("bookid", ""))
                if book_id and book_id not in processed_ids:
                    if d not in new_latest:
                        new_latest.append(d)
            
            # --- SYSTEM INTERLEAVED (Interleaving 3 sources) ---
            queue = [] # List of (drama_obj, source_name)
            i, j, k = 0, 0, 0
            while i < len(new_trending) or j < len(new_popular) or k < len(new_latest):
                if i < len(new_trending):
                    queue.append((new_trending[i], "trending"))
                    i += 1
                if j < len(new_popular):
                    queue.append((new_popular[j], "popular"))
                    j += 1
                if k < len(new_latest):
                    queue.append((new_latest[k], "latest"))
                    k += 1
            
            # Shuffle the queue to process in random order as requested
            random.shuffle(queue)
            
            # --- FALLBACK: Popular Search (Jika keduanya kosong) ---
            if not queue and not is_initial_run:
                logger.info("ℹ️ Both APIs up to date. Fetching Popular Search fallback...")
                pop_dramas = await get_latest_dramas(pages=1, types=["populersearch"]) or []
                pop_new = [d for d in pop_dramas if str(d.get("bookId") or d.get("id") or d.get("bookid", "")) not in processed_ids]
                if pop_new:
                    random_drama = random.choice(pop_new)
                    queue = [(random_drama, "microdrama")]
                    logger.info(f"🎲 Random popular picked: {random_drama.get('title')}")
                else:
                    logger.info("😴 No new dramas found in any source.")
            
            new_found = 0
            
            for drama, source in queue:
                if not BotState.is_auto_running:
                    break
                    
                book_id = str(drama.get("bookId") or drama.get("id") or drama.get("bookid", ""))
                title = drama.get("title") or drama.get("bookName") or drama.get("name") or "Unknown"
                
                if not book_id:
                    continue
                    
                # Skip if ID or Title already processed
                if book_id in processed_ids or title in processed_titles:
                    continue

                # Mark as processed immediately
                processed_ids.add(book_id)
                processed_titles.add(title)
                save_processed(processed_ids)
                
                new_found += 1
                logger.info(f"✨ [{source.upper()}] Picked Randomly: {title} ({book_id}). Starting process...")
                    
                # Notify admin
                try:
                    await client.send_message(ADMIN_ID, f"🆕 **Auto-System Mendeteksi Drama Baru!**\n🎬 `[{source.upper()}] {title}`\n🆔 `{book_id}`\n⏳ Memproses download & merge...")
                except: pass
                
                BotState.is_processing = True
                # Process to target channel
                success = await process_drama_full(book_id, AUTO_CHANNEL, source=source)
                BotState.is_processing = False
                
                if success:
                    logger.info(f"✅ Finished {title}")
                    try:
                        await client.send_message(ADMIN_ID, f"✅ Sukses Auto-Post: **{title}** ke channel.")
                    except: pass
                else:
                    logger.error(f"❌ Failed to process {title}")
                    BotState.is_auto_running = False
                    try:
                        await client.send_message(ADMIN_ID, f"🚨 **ERROR**: Proses `{title}` gagal!\n🛑 **Auto-mode OTOMATIS BERHENTI**.\nCek /panel untuk menghidupkan kembali.")
                    except: pass
                    break
                
                # Prevent hitting API/Telegram rate limits too hard
                # Cooldown 30 minutes after processing
                logger.info("💤 Auto-mode cooling down for 30 minutes...")
                await asyncio.sleep(30 * 60)
            
            if new_found == 0:
                logger.info("😴 No new dramas found in this scan.")
            
            is_initial_run = False
            
            # Wait for next interval but break early if auto_running is changed
            for _ in range(interval * 60):
                if not BotState.is_auto_running:
                    break
                await asyncio.sleep(1)
            
        except Exception as e:
            logger.error(f"⚠️ Error in auto_mode_loop: {e}")
            await asyncio.sleep(60) # retry after 1 min

if __name__ == '__main__':
    logger.info("Initializing Dramabox Auto-Bot...")
    
    # Start auto loop and keep the client running
    client.loop.create_task(auto_mode_loop())
    
    logger.info("Bot is active and monitoring.")
    client.run_until_disconnected()
