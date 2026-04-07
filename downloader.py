import os
import asyncio
import httpx
import logging

logger = logging.getLogger(__name__)

async def download_file(url: str, path: str, progress_callback=None):
    """Downloads a single file or stream using ffmpeg if it's an m3u8, with retries."""
    for attempt in range(3):
        timeout = 60 + (attempt * 120) # Increase timeout: 60s, 180s, 300s
        try:
            # Check if it's m3u8
            if ".m3u8" in url.split('?')[0]:
                import subprocess
                logger.info(f"Downloading stream (Attempt {attempt+1}, Timeout {timeout}s): {url}")
                # Use ffmpeg for HLS
                # FFmpeg handles its own retries for sockets usually, but we can wrap it
                cmd = [
                    "ffmpeg", "-y", 
                    "-timeout", str(timeout * 1000000), # microseconds
                    "-i", url, 
                    "-c", "copy", 
                    "-bsf:a", "aac_adtstoasc", 
                    path
                ]
                process = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE
                )
                try:
                    # Allow extra time for communication
                    stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout + 30)
                except asyncio.TimeoutError:
                    try: process.kill()
                    except: pass
                    raise Exception("FFmpeg process timed out")

                if process.returncode == 0:
                    return True
                else:
                    logger.warning(f"FFmpeg attempt {attempt+1} failed: {stderr.decode()}")
                    continue # Retry
            
            # Regular direct download
            async with httpx.AsyncClient(timeout=timeout) as http_client:
                async with http_client.stream("GET", url) as response:
                    response.raise_for_status()
                    
                    total_size = int(response.headers.get("Content-Length", 0))
                    download_size = 0
                    
                    with open(path, "wb") as f:
                        async for chunk in response.aiter_bytes():
                            f.write(chunk)
                            download_size += len(chunk)
                            if progress_callback:
                                await progress_callback(download_size, total_size)
                return True
        except Exception as e:
            logger.error(f"Attempt {attempt+1} failed for {url}: {e}")
            if attempt < 2:
                await asyncio.sleep(5)
            else:
                return False
    return False

async def download_all_episodes(episodes, download_dir: str, semaphore_count: int = 3):
    """
    Downloads all episodes concurrently.
    episodes: list of dicts with 'episodeNum' and 'playUrl' (or similar based on API)
    """
    os.makedirs(download_dir, exist_ok=True)
    semaphore = asyncio.Semaphore(semaphore_count)

    tasks = []
    
    async def limited_download(ep):
        async with semaphore:
            # Sort episodes by episodeNum
            ep_num = str(ep.get('episode', 'unk')).zfill(3)
            filename = f"episode_{ep_num}.mp4"
            filepath = os.path.join(download_dir, filename)
            
            url = None
            # Check 'videos' field
            videos = ep.get('videos', [])
            if isinstance(videos, list) and videos:
                url = videos[0].get('url')
                for video in videos:
                    if video.get('quality') in ['1080P', '720P', '1080p', '720p']:
                        url = video.get('url')
                        break
            
            # Check 'streams' field if url is still None
            if not url:
                streams = ep.get('streams', [])
                if isinstance(streams, list) and streams:
                    url = streams[0].get('url')
                    for stream in streams:
                        if stream.get('quality') in ['1080P', '720P', '1080p', '720p']:
                            url = stream.get('url')
                            break

            # Fallback if both are empty but other fields exist
            if not url:
                url = ep.get('playUrl') or ep.get('url')

            if not url:
                logger.error(f"No URL found for episode {ep_num}. Ep data: {ep}")
                return True # Treating missing URL as skip, not failure
                
            success = await download_file(url, filepath)
            if success:
                logger.info(f"Downloaded {filename}")
            else:
                logger.error(f"Failed to download episode {ep_num}")
            return True # Allow other episodes even if one fails

    results = await asyncio.gather(*(limited_download(ep) for ep in episodes))
    # Check if we at least have some files
    files = [f for f in os.listdir(download_dir) if f.endswith(".mp4")]
    return len(files) > 0
