import re
import difflib
import yt_dlp
from typing import List, Dict, Any, Tuple

def extract_playlist_items(playlist_url: str) -> List[Dict[str, Any]]:
    """Extract flat metadata from a YouTube playlist using yt-dlp.
    
    Returns a list of dictionaries with keys:
        - id: str (video ID)
        - title: str (video title)
        - url: str (video watch URL)
        - uploader: str (uploader name, defaults to "Unknown")
        - original_index: int (0-based index in the playlist)
    """
    ydl_opts = {
        'quiet': True,
        'extract_flat': True,
        'skip_download': True,
    }
    
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        playlist_dict = ydl.extract_info(playlist_url, download=False)
        
        if not playlist_dict:
            raise ValueError("Failed to retrieve playlist details. Check the URL.")
            
        entries = playlist_dict.get('entries', [])
        items = []
        
        for idx, entry in enumerate(entries):
            if not entry:
                continue
            
            video_id = entry.get('id')
            title = entry.get('title') or "Unknown Title"
            uploader = entry.get('uploader') or entry.get('channel') or "Unknown Uploader"
            
            # Construct standard watch URL if missing
            url = entry.get('url') or entry.get('webpage_url')
            if not url and video_id:
                url = f"https://www.youtube.com/watch?v={video_id}"
                
            items.append({
                'id': video_id,
                'title': title,
                'url': url or "",
                'uploader': uploader,
                'original_index': idx
            })
            
        return items

def normalize_title(title: str) -> str:
    """Normalize a title for fuzzy duplicate comparisons."""
    if not title:
        return ""
    title = title.lower()
    
    # Remove bracketed and parenthesized info (e.g. "[Official Video]", "(HD)")
    title = re.sub(r'\[.*?\]|\(.*?\)', '', title)
    
    # Remove common promotional/quality keywords
    keywords = r'\b(official|music|video|audio|lyrics?|lyric|hd|mv|4k|hq|ft|feat|featuring|remastered|cover)\b'
    title = re.sub(keywords, '', title)
    
    # Remove non-alphanumeric characters except spaces
    title = re.sub(r'[^a-z0-9\s]', '', title)
    
    # Collapse multiple spaces and strip
    title = re.sub(r'\s+', ' ', title).strip()
    return title

def normalize_artist_name(name: str) -> str:
    """Normalize artist/channel names for comparison."""
    if not name:
        return ""
    name = name.lower()
    
    # Strip common prefixes like "the "
    name = re.sub(r'^the\s+', '', name)
    
    # Remove all non-alphanumeric characters
    name = re.sub(r'[^a-z0-9]', '', name)
    return name

def extract_official_artist(uploader: str) -> Tuple[str, bool]:
    """Extract normalized artist name from uploader if it appears to be an official artist channel.
    
    Returns:
        Tuple[str, bool]: (normalized_artist_name, is_official)
    """
    if not uploader:
        return "", False
        
    uploader_lower = uploader.lower()
    
    # Common official suffixes / markers
    official_suffixes = [
        " - topic",
        " vevo",
        "vevo",
        " official",
        "official channel",
        "official artist channel"
    ]
    
    is_official = False
    artist_name = uploader
    
    for suffix in official_suffixes:
        if suffix == "vevo" and uploader_lower.endswith("vevo"):
            artist_name = uploader[:-4]
            is_official = True
            break
        elif suffix in uploader_lower:
            idx = uploader_lower.rfind(suffix)
            artist_name = uploader[:idx]
            is_official = True
            break
            
    norm_artist = normalize_artist_name(artist_name)
    return norm_artist, is_official

def is_artist_compatible(item_a: Dict[str, Any], item_b: Dict[str, Any]) -> bool:
    """Check if the two videos are uploaded by compatible artists."""
    uploader_a = item_a.get('uploader') or ""
    uploader_b = item_b.get('uploader') or ""
    
    artist_a, is_official_a = extract_official_artist(uploader_a)
    artist_b, is_official_b = extract_official_artist(uploader_b)
    
    # If both are official artist channels and they don't match, they are incompatible
    if is_official_a and is_official_b:
        if artist_a != artist_b:
            return False
            
    return True

def get_version_markers(title: str) -> set[str]:
    """Extract version markers (e.g., 'live', 'remix', 'acoustic') from a video title."""
    if not title:
        return set()
    title_lower = title.lower()
    markers = set()
    
    version_keywords = ['live', 'remix', 'acoustic', 'unplugged', 'instrumental', 'demo', 'karaoke', 'mix', 'cover']
    
    # 1. Find inside parentheses/brackets
    parenthesized = re.findall(r'\[(.*?)\]|\((.*?)\)', title_lower)
    for group in parenthesized:
        for text in group:
            if not text:
                continue
            for kw in version_keywords:
                if re.search(r'\b' + kw + r'\b', text):
                    markers.add(kw)
                    
    # 2. Find after a separator (like dash) at the end of the title
    parts = re.split(r'\s+[-–—|:]\s+', title_lower)
    if len(parts) >= 2:
        last_part = parts[-1]
        for kw in version_keywords:
            if re.search(r'\b' + kw + r'\b', last_part):
                markers.add(kw)
                
    return markers

def are_versions_compatible(title_a: str, title_b: str) -> bool:
    """Check if two video titles represent compatible versions of a song."""
    return get_version_markers(title_a) == get_version_markers(title_b)

def find_duplicates(items: List[Dict[str, Any]], fuzzy_threshold: float = 0.85) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Find exact and fuzzy duplicates in the playlist items.
    
    Returns:
        Tuple of (exact_duplicates, fuzzy_duplicates)
        
        exact_duplicates structure:
        List of Dicts:
            {
                'id': str,
                'title': str,
                'uploader': str,
                'url': str,
                'occurrences': List[int]  # List of 0-based indices in playlist
            }
            
        fuzzy_duplicates structure:
        List of Dicts:
            {
                'video_a': Dict[str, Any],  # Item A info
                'video_b': Dict[str, Any],  # Item B info
                'similarity': float         # 0.0 - 1.0 similarity ratio
            }
    """
    # 1. Detect Exact Duplicates (Same Video ID)
    id_map = {}
    for idx, item in enumerate(items):
        vid_id = item['id']
        if not vid_id:
            continue
        if vid_id not in id_map:
            id_map[vid_id] = []
        id_map[vid_id].append(item)
        
    exact_duplicates = []
    exact_duplicate_ids = set()
    
    for vid_id, occurrences in id_map.items():
        if len(occurrences) > 1:
            first_occ = occurrences[0]
            exact_duplicates.append({
                'id': vid_id,
                'title': first_occ['title'],
                'uploader': first_occ['uploader'],
                'url': first_occ['url'],
                'occurrences': [occ['original_index'] for occ in occurrences]
            })
            exact_duplicate_ids.add(vid_id)
            
    # 2. Detect Fuzzy Duplicates
    # We only check videos that don't have the exact same ID (which are already in exact duplicates)
    # We will deduplicate items by ID first (taking the first occurrence) to avoid duplicate pairs
    unique_items_map = {}
    for item in items:
        vid_id = item['id']
        if vid_id and vid_id not in unique_items_map:
            unique_items_map[vid_id] = item
            
    unique_items = list(unique_items_map.values())
    
    # Pre-calculate normalized titles
    normalized_titles = {}
    words_sets = {}
    for item in unique_items:
        norm = normalize_title(item['title'])
        normalized_titles[item['id']] = norm
        words_sets[item['id']] = set(norm.split())
        
    fuzzy_duplicates = []
    n = len(unique_items)
    
    for i in range(n):
        item_a = unique_items[i]
        id_a = item_a['id']
        norm_a = normalized_titles[id_a]
        words_a = words_sets[id_a]
        
        if not norm_a:
            continue
            
        for j in range(i + 1, n):
            item_b = unique_items[j]
            id_b = item_b['id']
            norm_b = normalized_titles[id_b]
            words_b = words_sets[id_b]
            
            if not norm_b:
                continue
                
            # Quick Pre-filter: Word set overlap (Jaccard similarity/intersection)
            # If there's zero or very low overlap, they can't be similar
            union_len = len(words_a | words_b)
            if union_len == 0:
                continue
                
            intersection_len = len(words_a & words_b)
            word_ratio = intersection_len / union_len
            
            # If word overlap ratio is extremely low (e.g. less than 20% of words overlap),
            # skip the expensive SequenceMatcher.
            if word_ratio < 0.2:
                continue
                
            # Compute full sequence matcher ratio
            similarity = difflib.SequenceMatcher(None, norm_a, norm_b).ratio()
            
            if similarity >= fuzzy_threshold:
                if is_artist_compatible(item_a, item_b) and are_versions_compatible(item_a['title'], item_b['title']):
                    fuzzy_duplicates.append({
                        'video_a': item_a,
                        'video_b': item_b,
                        'similarity': similarity
                    })
                
    # Sort fuzzy duplicates by highest similarity first
    fuzzy_duplicates.sort(key=lambda x: x['similarity'], reverse=True)
    
    return exact_duplicates, fuzzy_duplicates

def extract_playlist_id(url: str) -> str:
    """Extract playlist ID from a YouTube or YouTube Music playlist URL."""
    match = re.search(r"[?&]list=([^#\&\?]+)", url)
    return match.group(1) if match else url

def fetch_playlist_items_api(playlist_id: str, credentials) -> List[Dict[str, Any]]:
    """Fetch playlist items using the official YouTube Data API v3.
    
    Includes the 'playlist_item_id' which is required for deletion.
    """
    from googleapiclient.discovery import build
    
    youtube = build("youtube", "v3", credentials=credentials)
    
    request = youtube.playlistItems().list(
        part="snippet,contentDetails",
        playlistId=playlist_id,
        maxResults=50
    )
    
    items = []
    idx = 0
    
    while request:
        response = request.execute()
        
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            content_details = item.get("contentDetails", {})
            
            video_id = content_details.get("videoId")
            title = snippet.get("title") or "Unknown Title"
            uploader = snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle") or "Unknown Uploader"
            playlist_item_id = item.get("id")
            
            url = f"https://www.youtube.com/watch?v={video_id}"
            
            items.append({
                'id': video_id,
                'title': title,
                'url': url,
                'uploader': uploader,
                'original_index': idx,
                'playlist_item_id': playlist_item_id  # Unique ID for deletion
            })
            idx += 1
            
        request = youtube.playlistItems().list_next(request, response)
        
    return items

def delete_playlist_item_api(playlist_item_id: str, credentials):
    """Delete a playlist item using the official YouTube Data API v3."""
    from googleapiclient.discovery import build
    
    youtube = build("youtube", "v3", credentials=credentials)
    youtube.playlistItems().delete(id=playlist_item_id).execute()
