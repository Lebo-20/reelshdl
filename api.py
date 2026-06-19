import httpx
import logging
import os

logger = logging.getLogger(__name__)

# ReelShort API Configuration
BASE_URL = "https://reelshort.dramabos.online"
AUTH_CODE = "A8D6AB170F7B89F2182561D3B32F390D"

async def get_drama_detail(book_id: str):
    """Fetches drama detail from ReelShort API."""
    url = f"{BASE_URL}/detail/{book_id}"
    params = {
        "lang": "in"
    }
    
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            if data and isinstance(data, dict):
                if data.get("success") and "data" in data:
                    return data["data"]
                return data
            return None
        except Exception as e:
            logger.error(f"Error fetching drama detail for {book_id}: {e}")
            return None

async def get_all_episodes(book_id: str):
    """Fetches all episodes for a drama from ReelShort API."""
    url = f"{BASE_URL}/allepisodes/{book_id}"
    params = {
        "code": AUTH_CODE
    }
    
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
            if data and isinstance(data, dict):
                if data.get("success") and "data" in data:
                    return data["data"]
                # Fallback if it returns the list directly
                return data.get("episodes", [])
            elif isinstance(data, list):
                return data
            return []
        except Exception as e:
            logger.error(f"Error fetching episodes for {book_id}: {e}")
            return []

async def get_latest_dramas(pages=1, types=None):
    """Fetches latest dramas using Trending/Home endpoints of ReelShort API."""
    all_dramas = []
    
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            # We'll use the trending endpoint as the primary "latest" source
            url = f"{BASE_URL}/trending"
            params = {"lang": "in"}
            
            response = await client.get(url, params=params)
            if response.status_code == 200:
                data = response.json()
                if data.get("success") and "data" in data:
                    items = data["data"]
                    if isinstance(items, list):
                        all_dramas.extend(items)
                    elif isinstance(items, dict) and "data" in items:
                        all_dramas.extend(items["data"])
        except Exception as e:
            logger.error(f"Error fetching trending dramas: {e}")
    
    return all_dramas

async def get_latest_idramas(pages=1):
    """
    Fetches latest dramas from ReelShort Home sections. 
    Mapped to the old get_latest_idramas to maintain main.py compatibility.
    """
    return await get_popular_dramas()

async def get_trending_dramas():
    """Fetches dramas from Trending endpoint."""
    all_dramas = []
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            url = f"{BASE_URL}/trending"
            params = {"lang": "in"}
            response = await client.get(url, params=params)
            if response.status_code == 200:
                data = response.json()
                if data.get("success") and "data" in data:
                    items = data["data"]
                    if isinstance(items, list):
                        all_dramas.extend(items)
                    elif isinstance(items, dict) and "data" in items:
                        all_dramas.extend(items["data"])
        except Exception as e:
            logger.error(f"Error fetching trending: {e}")
    return all_dramas

async def get_popular_dramas():
    """Fetches dramas from Home Populer tab."""
    all_dramas = []
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            url = f"{BASE_URL}/home"
            params = {"tab": "populer", "lang": "in"}
            resp = await client.get(url, params=params)
            if resp.status_code == 200:
                home_data = resp.json()
                sections = home_data.get("data", [])
                if isinstance(sections, list):
                    for section in sections:
                        items = section.get("data", [])
                        if isinstance(items, list):
                            all_dramas.extend(items)
        except Exception as e:
            logger.error(f"Error fetching popular: {e}")
    return all_dramas

async def get_latest_list():
    """Fetches dramas from Home Terbaru tab."""
    all_dramas = []
    async with httpx.AsyncClient(timeout=30) as client:
        try:
            url = f"{BASE_URL}/home"
            params = {"tab": "terbaru", "lang": "in"}
            resp = await client.get(url, params=params)
            if resp.status_code == 200:
                home_data = resp.json()
                sections = home_data.get("data", [])
                if isinstance(sections, list):
                    for section in sections:
                        items = section.get("data", [])
                        if isinstance(items, list):
                            all_dramas.extend(items)
        except Exception as e:
            logger.error(f"Error fetching latest list: {e}")
    return all_dramas

async def search_dramas(keyword: str, pages=1):
    """Searches dramas by keyword using ReelShort API."""
    all_dramas = []
    
    async with httpx.AsyncClient(timeout=30) as client:
        url = f"{BASE_URL}/search"
        params = {
            "q": keyword,
            "lang": "in",
            "page": pages
        }
            
        try:
            response = await client.get(url, params=params)
            if response.status_code == 200:
                data = response.json()
                if data.get("success") and "data" in data:
                    items = data["data"]
                    if isinstance(items, list):
                        all_dramas.extend(items)
                    elif isinstance(items, dict) and "data" in items:
                        all_dramas.extend(items["data"])
        except Exception as e:
            logger.error(f"Error searching dramas for keyword '{keyword}': {e}")
    
    return all_dramas

# Aliases for details and episodes to support iDrama naming if needed
async def get_idrama_detail(book_id: str):
    return await get_drama_detail(book_id)

async def get_idrama_all_episodes(book_id: str):
    return await get_all_episodes(book_id)
