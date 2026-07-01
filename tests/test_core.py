import pytest
from yt_duplicate_checker.core import normalize_title, find_duplicates

def test_normalize_title():
    # Test lowercase and basic cleaning
    assert normalize_title("Hello World") == "hello world"
    
    # Test bracket removal
    assert normalize_title("Some Song [Official Video]") == "some song"
    assert normalize_title("Some Song (Lyrics Video) (HD)") == "some song"
    
    # Test keywords removal
    assert normalize_title("Remastered Audio of a Cover featuring Singer") == "of a singer"
    
    # Test punctuation removal
    assert normalize_title("What's up, Doc!?") == "whats up doc"
    
    # Test multiple whitespace collapsing
    assert normalize_title("  Too   many   spaces   ") == "too many spaces"

def test_find_exact_duplicates():
    items = [
        {'id': 'vid1', 'title': 'Title One', 'uploader': 'Chan1', 'url': 'url1', 'original_index': 0},
        {'id': 'vid2', 'title': 'Title Two', 'uploader': 'Chan2', 'url': 'url2', 'original_index': 1},
        {'id': 'vid1', 'title': 'Title One (Duplicate)', 'uploader': 'Chan1', 'url': 'url1', 'original_index': 2},
        {'id': 'vid3', 'title': 'Title Three', 'uploader': 'Chan3', 'url': 'url3', 'original_index': 3},
        {'id': 'vid2', 'title': 'Title Two', 'uploader': 'Chan2', 'url': 'url2', 'original_index': 4},
    ]
    
    exact, fuzzy = find_duplicates(items)
    
    # Check exact duplicates
    assert len(exact) == 2
    
    # Sort by ID for comparison
    exact_sorted = sorted(exact, key=lambda x: x['id'])
    
    assert exact_sorted[0]['id'] == 'vid1'
    assert exact_sorted[0]['occurrences'] == [0, 2]
    
    assert exact_sorted[1]['id'] == 'vid2'
    assert exact_sorted[1]['occurrences'] == [1, 4]
    
    # Fuzzy duplicate list should be empty here since titles are distinct or IDs match
    assert len(fuzzy) == 0

def test_find_fuzzy_duplicates():
    items = [
        {'id': 'vid1', 'title': 'The Beatles - Let It Be (Official Video)', 'uploader': 'Beatles', 'url': 'url1', 'original_index': 0},
        # Same song, different ID, slightly different title text
        {'id': 'vid2', 'title': 'Beatles - Let It Be (Lyrics)', 'uploader': 'FanChannel', 'url': 'url2', 'original_index': 1},
        # Completely different song
        {'id': 'vid3', 'title': 'Queen - Bohemian Rhapsody', 'uploader': 'Queen', 'url': 'url3', 'original_index': 2},
    ]
    
    exact, fuzzy = find_duplicates(items, fuzzy_threshold=0.8)
    
    assert len(exact) == 0
    assert len(fuzzy) == 1
    
    match = fuzzy[0]
    assert match['video_a']['id'] == 'vid1'
    assert match['video_b']['id'] == 'vid2'
    assert match['similarity'] >= 0.8

def test_extract_playlist_id():
    from yt_duplicate_checker.core import extract_playlist_id
    assert extract_playlist_id("https://www.youtube.com/playlist?list=PL12345") == "PL12345"
    assert extract_playlist_id("https://music.youtube.com/playlist?list=PL54321&feature=share") == "PL54321"
    assert extract_playlist_id("PL123") == "PL123"

from unittest.mock import MagicMock, patch

@patch("googleapiclient.discovery.build")
def test_fetch_playlist_items_api(mock_build):
    from yt_duplicate_checker.core import fetch_playlist_items_api
    
    # Mock credentials
    mock_creds = MagicMock()
    
    # Mock the discovery service chain
    mock_youtube = MagicMock()
    mock_build.return_value = mock_youtube
    
    mock_playlist_items = MagicMock()
    mock_youtube.playlistItems.return_value = mock_playlist_items
    
    # Mock list request
    mock_request = MagicMock()
    mock_playlist_items.list.return_value = mock_request
    
    # Mock response
    mock_response = {
        "items": [
            {
                "id": "pli_1",
                "snippet": {
                    "title": "Song 1",
                    "videoOwnerChannelTitle": "Artist 1"
                },
                "contentDetails": {
                    "videoId": "vid_1"
                }
            },
            {
                "id": "pli_2",
                "snippet": {
                    "title": "Song 2",
                    "channelTitle": "Artist 2"
                },
                "contentDetails": {
                    "videoId": "vid_2"
                }
            }
        ]
    }
    mock_request.execute.return_value = mock_response
    
    # Ensure list_next returns None to stop the loop
    mock_playlist_items.list_next.return_value = None
    
    # Call the API function
    items = fetch_playlist_items_api("playlist_abc", mock_creds)
    
    # Verify build call
    mock_build.assert_called_once_with("youtube", "v3", credentials=mock_creds)
    
    # Verify youtube.playlistItems().list parameters
    mock_playlist_items.list.assert_called_once_with(
        part="snippet,contentDetails",
        playlistId="playlist_abc",
        maxResults=50
    )
    
    # Verify result structure
    assert len(items) == 2
    assert items[0] == {
        'id': 'vid_1',
        'title': 'Song 1',
        'url': 'https://www.youtube.com/watch?v=vid_1',
        'uploader': 'Artist 1',
        'original_index': 0,
        'playlist_item_id': 'pli_1'
    }
    assert items[1] == {
        'id': 'vid_2',
        'title': 'Song 2',
        'url': 'https://www.youtube.com/watch?v=vid_2',
        'uploader': 'Artist 2',
        'original_index': 1,
        'playlist_item_id': 'pli_2'
    }

@patch("googleapiclient.discovery.build")
def test_delete_playlist_item_api(mock_build):
    from yt_duplicate_checker.core import delete_playlist_item_api
    
    mock_creds = MagicMock()
    mock_youtube = MagicMock()
    mock_build.return_value = mock_youtube
    
    mock_playlist_items = MagicMock()
    mock_youtube.playlistItems.return_value = mock_playlist_items
    
    mock_delete_request = MagicMock()
    mock_playlist_items.delete.return_value = mock_delete_request
    
    delete_playlist_item_api("pli_123", mock_creds)
    
    # Verify build and delete calls
    mock_build.assert_called_once_with("youtube", "v3", credentials=mock_creds)
    mock_playlist_items.delete.assert_called_once_with(id="pli_123")
    mock_delete_request.execute.assert_called_once()


def test_normalize_artist_name():
    from yt_duplicate_checker.core import normalize_artist_name
    assert normalize_artist_name("Stevie Wonder") == "steviewonder"
    assert normalize_artist_name("The Beatles") == "beatles"
    assert normalize_artist_name("Skee-Lo") == "skeelo"
    assert normalize_artist_name("") == ""

def test_extract_official_artist():
    from yt_duplicate_checker.core import extract_official_artist
    assert extract_official_artist("Stevie Wonder - Topic") == ("steviewonder", True)
    assert extract_official_artist("StevieWonderVEVO") == ("steviewonder", True)
    assert extract_official_artist("Skee-Lo - Topic") == ("skeelo", True)
    assert extract_official_artist("Queen Official") == ("queen", True)
    assert extract_official_artist("FanChannel") == ("fanchannel", False)

def test_find_duplicates_mismatched_artists():
    from yt_duplicate_checker.core import find_duplicates
    
    # Simulating the Stevie Wonder vs Skee-Lo case:
    # Titles are highly similar/identical normalized ("i wish"), but uploaders are official topic channels for different artists.
    items = [
        {'id': 'vid1', 'title': 'I Wish', 'uploader': 'Stevie Wonder - Topic', 'url': 'url1', 'original_index': 0},
        {'id': 'vid2', 'title': 'I Wish (Radio Edit)', 'uploader': 'Skee-Lo - Topic', 'url': 'url2', 'original_index': 1},
    ]
    
    exact, fuzzy = find_duplicates(items, fuzzy_threshold=0.85)
    
    assert len(exact) == 0
    # They shouldn't be matched as fuzzy duplicates since they are by different official artists
    assert len(fuzzy) == 0

def test_find_duplicates_compatible_artists():
    from yt_duplicate_checker.core import find_duplicates
    
    # If one is official artist and the other is a fan channel, they should still match (compatible)
    items = [
        {'id': 'vid1', 'title': 'I Wish', 'uploader': 'Stevie Wonder - Topic', 'url': 'url1', 'original_index': 0},
        {'id': 'vid2', 'title': 'I Wish (Radio Edit)', 'uploader': 'FanChannel', 'url': 'url2', 'original_index': 1},
    ]
    
    exact, fuzzy = find_duplicates(items, fuzzy_threshold=0.85)
    
    assert len(exact) == 0
    assert len(fuzzy) == 1
    assert fuzzy[0]['video_a']['id'] == 'vid1'
    assert fuzzy[0]['video_b']['id'] == 'vid2'


def test_get_version_markers():
    from yt_duplicate_checker.core import get_version_markers
    assert get_version_markers("Song") == set()
    assert get_version_markers("Song (Live)") == {"live"}
    assert get_version_markers("Song [Remix]") == {"remix"}
    assert get_version_markers("Live and Let Die") == set()
    assert get_version_markers("Live and Let Die (Live)") == {"live"}
    assert get_version_markers("Song (Official Audio)") == set()
    assert get_version_markers("Song - Live") == {"live"}
    assert get_version_markers("Song (Acoustic Version)") == {"acoustic"}

def test_are_versions_compatible():
    from yt_duplicate_checker.core import are_versions_compatible
    assert are_versions_compatible("Song", "Song (Live)") is False
    assert are_versions_compatible("Song (Live)", "Song (Remix)") is False
    assert are_versions_compatible("Song (Live)", "Song (Live at Wembley)") is True
    assert are_versions_compatible("Song", "Song (Official Video)") is True

def test_find_duplicates_mismatched_versions():
    from yt_duplicate_checker.core import find_duplicates
    items = [
        {'id': 'vid1', 'title': 'Song', 'uploader': 'Artist - Topic', 'url': 'url1', 'original_index': 0},
        {'id': 'vid2', 'title': 'Song (Live)', 'uploader': 'Artist - Topic', 'url': 'url2', 'original_index': 1},
        {'id': 'vid3', 'title': 'Song (Remix)', 'uploader': 'Artist - Topic', 'url': 'url3', 'original_index': 2},
    ]
    exact, fuzzy = find_duplicates(items, fuzzy_threshold=0.85)
    assert len(exact) == 0
    assert len(fuzzy) == 0



