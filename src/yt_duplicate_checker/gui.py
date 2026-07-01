import os
import sys
import threading
import webbrowser
import json
import gi

# Ensure GTK 4.0 and Libadwaita 1 are used
try:
    gi.require_version('Gtk', '4.0')
    gi.require_version('Adw', '1')
    from gi.repository import Gtk, Adw, GLib
except ValueError as e:
    print(f"Error initializing GTK/Libadwaita: {e}", file=sys.stderr)
    print("Please run: sudo dnf install python3-gobject gtk4 libadwaita", file=sys.stderr)
    sys.exit(1)

from yt_duplicate_checker.core import extract_playlist_items, find_duplicates

def safe_escape(text: str) -> str:
    """Escapes special characters like & or < to prevent GTK Pango markup errors."""
    if text is None:
        return ""
    return GLib.markup_escape_text(str(text))

class DuplicateCheckerWindow(Adw.ApplicationWindow):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        
        self.set_default_size(700, 650)
        self.set_title("YouTube Playlist Duplicate Checker")
        
        # Load Custom CSS styling
        self.setup_css()
        
        # Main Layout Box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.set_content(main_box)
        
        # Header Bar
        header = Adw.HeaderBar()
        main_box.append(header)
        
        # Scrolled Window for Scrollable Content
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        main_box.append(scrolled)
        
        # Inner Box for centering and padding
        inner_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        inner_box.set_margin_top(24)
        inner_box.set_margin_bottom(24)
        inner_box.set_margin_start(24)
        inner_box.set_margin_end(24)
        inner_box.add_css_class("main-content-container")
        scrolled.set_child(inner_box)
        
        # App Title & Description Hero
        hero_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hero_box.set_halign(Gtk.Align.CENTER)
        
        title_label = Gtk.Label(label="Playlist Duplicate Checker")
        title_label.add_css_class("title-1")
        title_label.add_css_class("app-hero-title")
        hero_box.append(title_label)
        
        desc_label = Gtk.Label(label="Find duplicate videos and titles inside public or unlisted YouTube playlists.")
        desc_label.add_css_class("body")
        desc_label.add_css_class("dim-label")
        hero_box.append(desc_label)
        
        inner_box.append(hero_box)
        
        # Input Section Group
        input_group = Adw.PreferencesGroup()
        input_group.set_title("Configuration")
        inner_box.append(input_group)
        
        # URL Entry Row
        self.url_row = Adw.EntryRow()
        self.url_row.set_title("Playlist URL")
        # Bind activate to pressing Enter key
        self.url_row.connect("entry-activated", lambda entry: self.on_check_clicked(None))
        input_group.add(self.url_row)
        
        # Sensitivity Slider
        slider_row = Adw.ActionRow()
        slider_row.set_title("Fuzzy Matching Sensitivity")
        slider_row.set_subtitle("Adjust similarity threshold for video titles")
        
        self.threshold_adj = Gtk.Adjustment(value=0.85, lower=0.50, upper=1.00, step_increment=0.05, page_increment=0.1)
        self.slider = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self.threshold_adj)
        self.slider.set_draw_value(True)
        self.slider.set_value_pos(Gtk.PositionType.RIGHT)
        self.slider.set_digits(2)
        self.slider.set_hexpand(True)
        self.slider.set_valign(Gtk.Align.CENTER)
        
        slider_row.add_suffix(self.slider)
        input_group.add(slider_row)
        
        # API Integration Group
        api_group = Adw.PreferencesGroup()
        api_group.set_title("YouTube API Integration")
        api_group.set_description("Provide Google OAuth credentials to enable direct deletion of duplicates from the app.")
        inner_box.append(api_group)
        
        self.client_id_row = Adw.EntryRow()
        self.client_id_row.set_title("OAuth Client ID")
        api_group.add(self.client_id_row)
        
        self.client_secret_row = Adw.EntryRow()
        self.client_secret_row.set_title("OAuth Client Secret")
        api_group.add(self.client_secret_row)
        
        self.api_status_row = Adw.ActionRow()
        self.api_status_row.set_title("Connection Status")
        self.api_status_row.set_subtitle("Not Connected (Read-Only via yt-dlp)")
        api_group.add(self.api_status_row)
        
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        btn_box.set_valign(Gtk.Align.CENTER)
        
        self.connect_btn = Gtk.Button(label="Connect Account")
        self.connect_btn.add_css_class("suggested-action")
        self.connect_btn.connect("clicked", self.on_connect_clicked)
        btn_box.append(self.connect_btn)
        
        self.disconnect_btn = Gtk.Button(label="Disconnect")
        self.disconnect_btn.add_css_class("destructive-action")
        self.disconnect_btn.connect("clicked", self.on_disconnect_clicked)
        btn_box.append(self.disconnect_btn)
        
        self.api_status_row.add_suffix(btn_box)
        
        # Action Row for Triggering Action & Spinner
        actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        actions_box.set_halign(Gtk.Align.CENTER)
        inner_box.append(actions_box)
        
        self.check_button = Gtk.Button(label="Check for Duplicates")
        self.check_button.add_css_class("suggested-action")
        self.check_button.add_css_class("pill")
        self.check_button.connect("clicked", self.on_check_clicked)
        actions_box.append(self.check_button)
        
        self.spinner = Gtk.Spinner()
        self.spinner.set_size_request(24, 24)
        actions_box.append(self.spinner)
        
        # Status text
        self.status_label = Gtk.Label(label="")
        self.status_label.add_css_class("body")
        self.status_label.add_css_class("dim-label")
        self.status_label.set_halign(Gtk.Align.CENTER)
        inner_box.append(self.status_label)
        
        # Results Cache
        self.exact_dups_cache = []
        self.fuzzy_dups_cache = []
        self.items_cache = []
        self.exact_lookup = {}
        self.fuzzy_lookup = {}
        self.is_yt_music = False
        self.false_positives = set()
        self.selected_indices = set()

        # View Stack for results
        self.view_stack = Adw.ViewStack()
        self.view_stack.set_vexpand(True)
        self.view_stack.set_visible(False)
        inner_box.append(self.view_stack)

        # Tab 1: Duplicates Page
        duplicates_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        
        # Bulk Actions Group (only visible when API is connected and duplicates exist)
        self.bulk_group = Adw.PreferencesGroup()
        self.bulk_group.set_title("Bulk Actions")
        self.bulk_group.set_visible(False)
        duplicates_page.append(self.bulk_group)
        
        bulk_row = Adw.ActionRow()
        bulk_row.set_title("Bulk Deletion")
        self.bulk_status_label = Gtk.Label(label="0 videos selected")
        self.bulk_status_label.set_valign(Gtk.Align.CENTER)
        bulk_row.add_prefix(self.bulk_status_label)
        
        bulk_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bulk_btn_box.set_valign(Gtk.Align.CENTER)
        
        self.select_redundant_btn = Gtk.Button(label="Select Redundant")
        self.select_redundant_btn.set_tooltip_text("Select all duplicates except the first copy of each")
        self.select_redundant_btn.connect("clicked", self.on_select_redundant_clicked)
        bulk_btn_box.append(self.select_redundant_btn)
        
        self.deselect_all_btn = Gtk.Button(label="Deselect All")
        self.deselect_all_btn.connect("clicked", self.on_deselect_all_clicked)
        bulk_btn_box.append(self.deselect_all_btn)
        
        self.delete_selected_btn = Gtk.Button(label="Delete Selected")
        self.delete_selected_btn.add_css_class("destructive-action")
        self.delete_selected_btn.connect("clicked", self.on_delete_selected_clicked)
        bulk_btn_box.append(self.delete_selected_btn)
        
        bulk_row.add_suffix(bulk_btn_box)
        self.bulk_group.add(bulk_row)
        
        # Filter & Sort Group inside Duplicates tab
        self.filter_group = Adw.PreferencesGroup()
        self.filter_group.set_title("Filter and Sort Duplicates")
        duplicates_page.append(self.filter_group)
        
        self.search_row = Adw.EntryRow()
        self.search_row.set_title("Search Title / Channel")
        self.search_row.connect("changed", lambda entry: self.render_results())
        self.filter_group.add(self.search_row)
        
        self.sort_row = Adw.ComboRow()
        self.sort_row.set_title("Sort Order")
        self.sort_row.set_model(Gtk.StringList.new(["Default (Similarity / First Position)", "Title (A-Z)"]))
        self.sort_row.connect("notify::selected", lambda combo, param: self.render_results())
        self.filter_group.add(self.sort_row)

        self.duplicates_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        duplicates_page.append(self.duplicates_box)

        stack_page_dups = self.view_stack.add_titled(duplicates_page, "duplicates", "Duplicates")
        stack_page_dups.set_icon_name("dialog-warning-symbolic")

        # Tab 2: Full Playlist Page
        full_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        self.full_filter_group = Adw.PreferencesGroup()
        self.full_filter_group.set_title("Search Full Playlist")
        full_page.append(self.full_filter_group)

        self.full_search_row = Adw.EntryRow()
        self.full_search_row.set_title("Search Song / Channel")
        self.full_search_row.connect("changed", lambda entry: self.render_full_playlist())
        
        self.remix_filter_btn = Gtk.Button(label="Show Remixes")
        self.remix_filter_btn.connect("clicked", self.on_remix_filter_clicked)
        self.remix_filter_btn.set_valign(Gtk.Align.CENTER)
        self.full_search_row.add_suffix(self.remix_filter_btn)
        
        self.full_filter_group.add(self.full_search_row)

        self.full_playlist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        full_page.append(self.full_playlist_box)

        stack_page_full = self.view_stack.add_titled(full_page, "full_list", "Full Playlist")
        stack_page_full.set_icon_name("media-playlist-symbolic")

        # Link ViewSwitcher below Header
        self.view_switcher = Adw.ViewSwitcher()
        self.view_switcher.set_stack(self.view_stack)
        self.view_switcher.set_halign(Gtk.Align.CENTER)
        self.view_switcher.set_margin_top(6)
        self.view_switcher.set_margin_bottom(6)
        self.view_switcher.set_visible(False)
        main_box.append(self.view_switcher)

        # Empty State Box Container
        self.empty_state_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        inner_box.append(self.empty_state_box)
        
        # Default Empty State View
        self.show_empty_state("No Data", "Enter a playlist URL and click check.", "media-playlist-symbolic")

        # Load last session config
        self.load_config()
        self.update_api_status()

    def load_config(self):
        """Loads persistent session configuration from disk."""
        config_dir = os.path.expanduser("~/.config/yt_duplicate_checker")
        config_file = os.path.join(config_dir, "config.json")
        try:
            if os.path.exists(config_file):
                with open(config_file, 'r') as f:
                    config = json.load(f)
                    last_url = config.get('last_url', '')
                    last_threshold = config.get('last_threshold', 0.85)
                    self.url_row.set_text(last_url)
                    self.threshold_adj.set_value(last_threshold)
                    
                    fps = config.get('false_positives', [])
                    self.false_positives = set(fps)
                    
                    client_id = config.get('client_id', '')
                    client_secret = config.get('client_secret', '')
                    self.client_id_row.set_text(client_id)
                    self.client_secret_row.set_text(client_secret)
        except Exception as e:
            print(f"Error loading configuration: {e}", file=sys.stderr)

    def save_config(self):
        """Saves current URL, threshold, false positives, and API credentials to disk."""
        config_dir = os.path.expanduser("~/.config/yt_duplicate_checker")
        config_file = os.path.join(config_dir, "config.json")
        try:
            os.makedirs(config_dir, exist_ok=True)
            config = {
                'last_url': self.url_row.get_text().strip(),
                'last_threshold': self.threshold_adj.get_value(),
                'false_positives': list(self.false_positives),
                'client_id': self.client_id_row.get_text().strip(),
                'client_secret': self.client_secret_row.get_text().strip()
            }
            with open(config_file, 'w') as f:
                json.dump(config, f)
        except Exception as e:
            print(f"Error saving configuration: {e}", file=sys.stderr)

    def update_api_status(self):
        creds = self.get_oauth_creds()
        if creds:
            self.api_status_row.set_subtitle("Connected to YouTube API")
            self.connect_btn.set_visible(False)
            self.disconnect_btn.set_visible(True)
            self.client_id_row.set_sensitive(False)
            self.client_secret_row.set_sensitive(False)
        else:
            self.api_status_row.set_subtitle("Not Connected (Read-Only via yt-dlp)")
            self.connect_btn.set_visible(True)
            self.disconnect_btn.set_visible(False)
            self.client_id_row.set_sensitive(True)
            self.client_secret_row.set_sensitive(True)

    def get_oauth_creds(self):
        config_dir = os.path.expanduser("~/.config/yt_duplicate_checker")
        token_file = os.path.join(config_dir, "token.json")
        if not os.path.exists(token_file):
            return None
            
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            
            creds = Credentials.from_authorized_user_file(
                token_file,
                scopes=["https://www.googleapis.com/auth/youtube"]
            )
            
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(token_file, "w") as f:
                    f.write(creds.to_json())
                    
            if creds and creds.valid:
                return creds
        except Exception as e:
            print(f"Error validating credentials: {e}", file=sys.stderr)
            
        return None

    def on_connect_clicked(self, button):
        client_id = self.client_id_row.get_text().strip()
        client_secret = self.client_secret_row.get_text().strip()
        
        if not client_id or not client_secret:
            self.show_message_dialog(
                "Credentials Required",
                "Please enter both Client ID and Client Secret from your Google Cloud Console."
            )
            return
            
        self.save_config()
        self.client_id_row.set_sensitive(False)
        self.client_secret_row.set_sensitive(False)
        self.connect_btn.set_sensitive(False)
        self.api_status_row.set_subtitle("Authenticating in browser...")
        
        threading.Thread(
            target=self.run_auth_thread,
            args=(client_id, client_secret),
            daemon=True
        ).start()

    def run_auth_thread(self, client_id, client_secret):
        try:
            from google_auth_oauthlib.flow import InstalledAppFlow
            client_config = {
                "installed": {
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": ["http://localhost"]
                }
            }
            scopes = ["https://www.googleapis.com/auth/youtube"]
            
            flow = InstalledAppFlow.from_client_config(client_config, scopes=scopes)
            creds = flow.run_local_server(port=0, prompt="select_account")
            
            config_dir = os.path.expanduser("~/.config/yt_duplicate_checker")
            os.makedirs(config_dir, exist_ok=True)
            token_file = os.path.join(config_dir, "token.json")
            with open(token_file, "w") as f:
                f.write(creds.to_json())
                
            GLib.idle_add(self.on_auth_success)
        except Exception as e:
            GLib.idle_add(self.on_auth_failed, str(e))

    def on_auth_success(self):
        self.connect_btn.set_sensitive(True)
        self.update_api_status()
        self.show_message_dialog("Authentication Successful", "Successfully connected to your YouTube account!")
        
    def on_auth_failed(self, error):
        self.connect_btn.set_sensitive(True)
        self.update_api_status()
        self.show_message_dialog("Authentication Failed", f"Could not authenticate: {error}")

    def on_disconnect_clicked(self, button):
        config_dir = os.path.expanduser("~/.config/yt_duplicate_checker")
        token_file = os.path.join(config_dir, "token.json")
        if os.path.exists(token_file):
            try:
                os.remove(token_file)
            except Exception as e:
                print(f"Error removing token file: {e}", file=sys.stderr)
        
        self.update_api_status()
        self.show_message_dialog("Disconnected", "Successfully disconnected from your YouTube account.")

    def show_message_dialog(self, title, body):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=title,
            body=body
        )
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.connect("response", lambda d, r: d.destroy())
        dialog.present()

    def confirm_and_delete(self, idx):
        if idx >= len(self.items_cache):
            return
            
        item = self.items_cache[idx]
        title = item['title']
        pos = idx + 1
        
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Delete Video?",
            body=f"Are you sure you want to delete position #{pos} from your YouTube playlist?\n\n\"{title}\""
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        
        def on_response(d, response_id):
            d.destroy()
            if response_id == "delete":
                self.delete_item_thread(idx)
                
        dialog.connect("response", on_response)
        dialog.present()

    def delete_item_thread(self, idx):
        self.set_busy(True)
        self.status_label.set_text(f"Deleting item at position #{idx + 1}...")
        
        threading.Thread(
            target=self.run_delete_thread,
            args=(idx,),
            daemon=True
        ).start()

    def run_delete_thread(self, idx):
        try:
            item = self.items_cache[idx]
            playlist_item_id = item['playlist_item_id']
            creds = self.get_oauth_creds()
            if not creds:
                raise ValueError("Not connected to YouTube account.")
                
            from yt_duplicate_checker.core import delete_playlist_item_api
            delete_playlist_item_api(playlist_item_id, creds)
            
            GLib.idle_add(self.on_delete_success, idx)
        except Exception as e:
            GLib.idle_add(self.on_delete_failed, str(e))

    def on_delete_success(self, idx):
        self.set_busy(False)
        self.status_label.set_text("Deletion successful.")
        
        # Remove the deleted item locally
        if idx < len(self.items_cache):
            self.items_cache.pop(idx)
            # Re-index remaining items
            for i, item in enumerate(self.items_cache):
                item['original_index'] = i
                
            # Re-run duplicates detection locally
            threshold = self.threshold_adj.get_value()
            exact_dups, fuzzy_dups = find_duplicates(self.items_cache, threshold)
            
            # Update cache and re-render GUI views
            self.show_results(self.items_cache, exact_dups, fuzzy_dups)

    def on_delete_failed(self, error_message):
        self.set_busy(False)
        self.status_label.set_text("Deletion failed.")
        
        if "403" in error_message or "forbidden" in error_message.lower():
            friendly_message = (
                "You do not have permission to delete items from this playlist.\n\n"
                "Please verify that you are the owner of the playlist and that your Google account "
                "has permission to edit it."
            )
            self.show_message_dialog("Permission Denied (403)", friendly_message)
        else:
            self.show_message_dialog("Deletion Failed", f"Could not delete item: {error_message}")

    def get_open_url(self, item) -> str:
        """Determines the correct URL to open (using music.youtube.com domain if the playlist is YouTube Music)."""
        video_id = item.get('id')
        if self.is_yt_music and video_id:
            return f"https://music.youtube.com/watch?v={video_id}"
        return item.get('url') or f"https://www.youtube.com/watch?v={video_id}"
        
    def setup_css(self):
        """Load and apply modern CSS styling."""
        css_provider = Gtk.CssProvider()
        css_data = """
        .app-hero-title {
            font-weight: 800;
            color: #3584e4;
        }
        .match-badge {
            font-weight: bold;
            padding: 4px 10px;
            border-radius: 9999px;
            font-size: 0.85rem;
            color: white;
            text-shadow: 0 1px 1px rgba(0,0,0,0.1);
        }
        .badge-exact {
            background-color: #e66100;
        }
        .badge-high {
            background-color: #2ec27e;
        }
        .badge-medium {
            background-color: #e5a50a;
        }
        .badge-low {
            background-color: #3584e4;
        }
        .video-btn {
            border-radius: 9999px;
            font-weight: 600;
            font-size: 0.85rem;
            padding: 4px 12px;
        }
        .exact-dup-row {
            background: rgba(230, 97, 0, 0.08);
            border-left: 5px solid #e66100;
        }
        .fuzzy-dup-row {
            background: rgba(229, 165, 10, 0.06);
            border-left: 5px solid #e5a50a;
        }
        """
        css_provider.load_from_data(css_data.encode('utf-8'))
        Gtk.StyleContext.add_provider_for_display(
            self.get_display(),
            css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def show_empty_state(self, title, description, icon_name):
        """Displays a clean helper screen when there are no results."""
        self.clear_results()
        status_page = Adw.StatusPage()
        status_page.set_title(title)
        status_page.set_description(description)
        status_page.set_icon_name(icon_name)
        self.empty_state_box.append(status_page)

    def clear_results(self):
        """Clear all content inside the results areas."""
        self.selected_indices.clear()
        self.bulk_group.set_visible(False)
        while child := self.empty_state_box.get_first_child():
            self.empty_state_box.remove(child)
        while child := self.duplicates_box.get_first_child():
            self.duplicates_box.remove(child)
        while child := self.full_playlist_box.get_first_child():
            self.full_playlist_box.remove(child)

    def set_busy(self, is_busy):
        """Enable or disable input components during network calls."""
        self.url_row.set_sensitive(not is_busy)
        self.slider.set_sensitive(not is_busy)
        self.check_button.set_sensitive(not is_busy)
        
        if is_busy:
            self.spinner.start()
        else:
            self.spinner.stop()

    def on_check_clicked(self, button):
        url = self.url_row.get_text().strip()
        if not url:
            self.show_empty_state("Invalid URL", "Please enter a valid YouTube Playlist link.", "dialog-warning-symbolic")
            return
            
        self.save_config()
        self.set_busy(True)
        self.clear_results()
        self.is_yt_music = "music.youtube.com" in url
        self.filter_group.set_visible(False)
        self.search_row.set_text("")
        self.sort_row.set_selected(0)
        self.full_search_row.set_text("")
        self.view_stack.set_visible(False)
        self.view_switcher.set_visible(False)
        
        # Display large loader inside empty_state_box
        spinner = Gtk.Spinner()
        spinner.set_size_request(48, 48)
        spinner.set_halign(Gtk.Align.CENTER)
        spinner.set_valign(Gtk.Align.CENTER)
        spinner.start()
        self.empty_state_box.append(spinner)
        
        self.status_label.set_text("Connecting to YouTube...")
        
        threshold = self.threshold_adj.get_value()
        
        # Launch thread to run analysis asynchronously
        threading.Thread(
            target=self.run_check_thread,
            args=(url, threshold),
            daemon=True
        ).start()

    def run_check_thread(self, url, threshold):
        try:
            creds = self.get_oauth_creds()
            if creds:
                GLib.idle_add(self.update_status, "Extracting playlist ID...")
                from yt_duplicate_checker.core import extract_playlist_id, fetch_playlist_items_api
                playlist_id = extract_playlist_id(url)
                
                GLib.idle_add(self.update_status, "Extracting playlist videos via YouTube API...")
                items = fetch_playlist_items_api(playlist_id, creds)
            else:
                GLib.idle_add(self.update_status, "Extracting playlist videos...")
                items = extract_playlist_items(url)
            
            GLib.idle_add(self.update_status, f"Analyzing {len(items)} videos for duplicates...")
            exact_dups, fuzzy_dups = find_duplicates(items, threshold)
            
            GLib.idle_add(self.show_results, items, exact_dups, fuzzy_dups)
        except Exception as e:
            GLib.idle_add(self.on_check_failed, str(e))

    def update_status(self, text):
        self.status_label.set_text(text)

    def on_check_failed(self, error_message):
        self.set_busy(False)
        self.status_label.set_text("")
        self.show_empty_state("Failed to retrieve playlist", error_message, "dialog-error-symbolic")

    def on_dismiss_exact(self, dup_id):
        self.false_positives.add(dup_id)
        self.save_config()
        self.render_results()
        self.render_full_playlist()

    def on_dismiss_fuzzy(self, pair_key):
        self.false_positives.add(pair_key)
        self.save_config()
        self.render_results()
        self.render_full_playlist()

    def show_results(self, items, exact_dups, fuzzy_dups):
        self.set_busy(False)
        self.status_label.set_text(f"Scanned {len(items)} videos.")
        
        self.items_cache = items
        self.exact_dups_cache = exact_dups
        self.fuzzy_dups_cache = fuzzy_dups

        # Populate Lookup maps for Full Playlist View
        self.exact_lookup = {}
        for dup in exact_dups:
            occs = dup['occurrences']
            for idx in occs:
                self.exact_lookup[idx] = [o for o in occs if o != idx]

        self.fuzzy_lookup = {}
        for pair in fuzzy_dups:
            idx_a = pair['video_a']['original_index']
            idx_b = pair['video_b']['original_index']
            sim = pair['similarity']
            
            if idx_a not in self.fuzzy_lookup:
                self.fuzzy_lookup[idx_a] = []
            self.fuzzy_lookup[idx_a].append((idx_b, sim))
            
            if idx_b not in self.fuzzy_lookup:
                self.fuzzy_lookup[idx_b] = []
            self.fuzzy_lookup[idx_b].append((idx_a, sim))

        # Clear spinner/loader
        self.clear_results()

        if not exact_dups and not fuzzy_dups:
            self.view_stack.set_visible(False)
            self.view_switcher.set_visible(False)
            self.show_empty_state(
                "No Duplicates Found",
                f"Analyzed {len(items)} items. The playlist is completely clean!",
                "emblem-ok-symbolic"
            )
            return

        # Show tabs
        self.view_stack.set_visible(True)
        self.view_switcher.set_visible(True)
        self.view_stack.set_visible_child_name("duplicates")
        
        # Populate views
        self.render_results()
        self.render_full_playlist()

    def render_results(self):
        # Clear previous widgets in duplicates_box
        while child := self.duplicates_box.get_first_child():
            self.duplicates_box.remove(child)
            
        # Get query and sorting selection
        query = self.search_row.get_text().strip().lower()
        sort_idx = self.sort_row.get_selected()
        
        # 1. Filter and Sort Exact Duplicates
        filtered_exact = []
        for dup in self.exact_dups_cache:
            if dup['id'] in self.false_positives:
                continue
            if not query or query in dup['title'].lower() or query in dup['uploader'].lower():
                filtered_exact.append(dup)
                
        if sort_idx == 1:  # Title (A-Z)
            filtered_exact.sort(key=lambda x: x['title'].lower())
        else:  # Default (Position)
            filtered_exact.sort(key=lambda x: x['occurrences'][0])
            
        # 2. Filter and Sort Fuzzy Duplicates
        filtered_fuzzy = []
        for pair in self.fuzzy_dups_cache:
            id_a = pair['video_a']['id']
            id_b = pair['video_b']['id']
            pair_key = f"{min(id_a, id_b)}_{max(id_a, id_b)}"
            if pair_key in self.false_positives:
                continue
                
            vid_a = pair['video_a']
            vid_b = pair['video_b']
            if not query or (
                query in vid_a['title'].lower() or
                query in vid_a['uploader'].lower() or
                query in vid_b['title'].lower() or
                query in vid_b['uploader'].lower()
            ):
                filtered_fuzzy.append(pair)
                
        if sort_idx == 1:  # Title (A-Z) of video A
            filtered_fuzzy.sort(key=lambda x: x['video_a']['title'].lower())
        else:  # Default (Similarity Score)
            filtered_fuzzy.sort(key=lambda x: x['similarity'], reverse=True)
            
        # Show bulk group if connected and duplicates exist
        has_dups = bool(filtered_exact or filtered_fuzzy)
        creds = self.get_oauth_creds()
        self.bulk_group.set_visible(has_dups and creds is not None)
        self.update_bulk_status()

        # Show message if everything was filtered out by the user's search
        if not filtered_exact and not filtered_fuzzy:
            status_page = Adw.StatusPage()
            status_page.set_title("No Matching Duplicates")
            status_page.set_description(f"No duplicate items match your search for '{query}'")
            status_page.set_icon_name("system-search-symbolic")
            self.duplicates_box.append(status_page)
            return
            
        # Render Filtered Exact Duplicates UI
        if filtered_exact:
            exact_group = Adw.PreferencesGroup()
            exact_group.set_title(f"Exact Duplicates ({len(filtered_exact)})")
            exact_group.set_description("Identical video IDs found multiple times in the playlist.")
            self.duplicates_box.append(exact_group)
            
            for dup in filtered_exact:
                expander = Adw.ExpanderRow()
                expander.set_title(safe_escape(dup['title']))
                expander.set_subtitle(safe_escape(f"Channel: {dup['uploader']} | {len(dup['occurrences'])} occurrences"))
                
                badge = Gtk.Label(label="EXACT")
                badge.add_css_class("match-badge")
                badge.add_css_class("badge-exact")
                expander.add_suffix(badge)
                
                group_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                group_btn_box.set_valign(Gtk.Align.CENTER)
                
                btn = Gtk.Button.new_from_icon_name("web-browser-symbolic")
                btn.set_tooltip_text("Open video in browser")
                btn.add_css_class("video-btn")
                btn.connect("clicked", lambda b, item=dup: webbrowser.open(self.get_open_url(item)))
                group_btn_box.append(btn)
                
                dismiss_btn = Gtk.Button.new_from_icon_name("list-remove-symbolic")
                dismiss_btn.set_tooltip_text("Dismiss exact duplicate")
                dismiss_btn.add_css_class("video-btn")
                dismiss_btn.add_css_class("destructive-action")
                dismiss_btn.connect("clicked", lambda b, dup_id=dup['id']: self.on_dismiss_exact(dup_id))
                group_btn_box.append(dismiss_btn)
                
                expander.add_suffix(group_btn_box)
                
                for occ_idx in dup['occurrences']:
                    pos = occ_idx + 1
                    child_row = Adw.ActionRow()
                    child_row.set_title(f"Position #{pos}")
                    
                    if creds is not None:
                        chk = Gtk.CheckButton()
                        chk.set_active(occ_idx in self.selected_indices)
                        chk.set_valign(Gtk.Align.CENTER)
                        chk.connect("toggled", self.on_checkbox_toggled, occ_idx)
                        child_row.add_prefix(chk)
                        
                        del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                        del_btn.add_css_class("video-btn")
                        del_btn.add_css_class("destructive-action")
                        del_btn.set_tooltip_text(f"Delete occurrence at position #{pos} from YouTube playlist")
                        del_btn.connect("clicked", lambda b, idx=occ_idx: self.confirm_and_delete(idx))
                        child_row.add_suffix(del_btn)
                        
                    expander.add_row(child_row)
                    
                exact_group.add(expander)
                
        # Render Filtered Fuzzy Duplicates UI
        if filtered_fuzzy:
            fuzzy_group = Adw.PreferencesGroup()
            fuzzy_group.set_title(f"Fuzzy Matches ({len(filtered_fuzzy)})")
            fuzzy_group.set_description("Different videos containing highly similar titles.")
            self.duplicates_box.append(fuzzy_group)
            
            for pair in filtered_fuzzy:
                vid_a = pair['video_a']
                vid_b = pair['video_b']
                sim = pair['similarity']
                pos_a = vid_a['original_index'] + 1
                pos_b = vid_b['original_index'] + 1
                
                expander = Adw.ExpanderRow()
                expander.set_title(safe_escape(vid_a['title']))
                expander.set_subtitle(safe_escape(
                    f"Channels: {vid_a['uploader']} vs {vid_b['uploader']}"
                ))
                
                sim_pct = sim * 100
                badge = Gtk.Label(label=f"{sim_pct:.0f}% Similarity")
                badge.add_css_class("match-badge")
                
                if sim_pct >= 95:
                    badge.add_css_class("badge-high")
                elif sim_pct >= 85:
                    badge.add_css_class("badge-medium")
                else:
                    badge.add_css_class("badge-low")
                expander.add_suffix(badge)
                
                id_a = vid_a['id']
                id_b = vid_b['id']
                pair_key = f"{min(id_a, id_b)}_{max(id_a, id_b)}"
                
                group_btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                group_btn_box.set_valign(Gtk.Align.CENTER)
                
                fp_btn = Gtk.Button.new_from_icon_name("list-remove-symbolic")
                fp_btn.set_tooltip_text("Mark as false positive")
                fp_btn.add_css_class("video-btn")
                fp_btn.add_css_class("destructive-action")
                fp_btn.connect("clicked", lambda b, key=pair_key: self.on_dismiss_fuzzy(key))
                group_btn_box.append(fp_btn)
                
                expander.add_suffix(group_btn_box)
                
                # Video A Row
                row_a = Adw.ActionRow()
                row_a.set_title(safe_escape(f"#{pos_a}: {vid_a['title']}"))
                row_a.set_subtitle(safe_escape(f"Channel: {vid_a['uploader']}"))
                
                if creds is not None:
                    chk_a = Gtk.CheckButton()
                    chk_a.set_active(vid_a['original_index'] in self.selected_indices)
                    chk_a.set_valign(Gtk.Align.CENTER)
                    chk_a.connect("toggled", self.on_checkbox_toggled, vid_a['original_index'])
                    row_a.add_prefix(chk_a)
                    
                    del_a = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                    del_a.add_css_class("video-btn")
                    del_a.add_css_class("destructive-action")
                    del_a.set_tooltip_text(f"Delete video at position #{pos_a} from YouTube playlist")
                    del_a.connect("clicked", lambda b, idx=vid_a['original_index']: self.confirm_and_delete(idx))
                    row_a.add_suffix(del_a)
                    
                btn_open_a = Gtk.Button.new_from_icon_name("web-browser-symbolic")
                btn_open_a.set_tooltip_text(f"Open video at position #{pos_a}")
                btn_open_a.add_css_class("video-btn")
                btn_open_a.connect("clicked", lambda b, item=vid_a: webbrowser.open(self.get_open_url(item)))
                row_a.add_suffix(btn_open_a)
                expander.add_row(row_a)
                
                # Video B Row
                row_b = Adw.ActionRow()
                row_b.set_title(safe_escape(f"#{pos_b}: {vid_b['title']}"))
                row_b.set_subtitle(safe_escape(f"Channel: {vid_b['uploader']}"))
                
                if creds is not None:
                    chk_b = Gtk.CheckButton()
                    chk_b.set_active(vid_b['original_index'] in self.selected_indices)
                    chk_b.set_valign(Gtk.Align.CENTER)
                    chk_b.connect("toggled", self.on_checkbox_toggled, vid_b['original_index'])
                    row_b.add_prefix(chk_b)
                    
                    del_b = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                    del_b.add_css_class("video-btn")
                    del_b.add_css_class("destructive-action")
                    del_b.set_tooltip_text(f"Delete video at position #{pos_b} from YouTube playlist")
                    del_b.connect("clicked", lambda b, idx=vid_b['original_index']: self.confirm_and_delete(idx))
                    row_b.add_suffix(del_b)
                    
                btn_open_b = Gtk.Button.new_from_icon_name("web-browser-symbolic")
                btn_open_b.set_tooltip_text(f"Open video at position #{pos_b}")
                btn_open_b.add_css_class("video-btn")
                btn_open_b.connect("clicked", lambda b, item=vid_b: webbrowser.open(self.get_open_url(item)))
                row_b.add_suffix(btn_open_b)
                expander.add_row(row_b)
                
                fuzzy_group.add(expander)

    def render_full_playlist(self):
        while child := self.full_playlist_box.get_first_child():
            self.full_playlist_box.remove(child)
            
        if not self.items_cache:
            return
            
        query = self.full_search_row.get_text().strip().lower()
        
        list_group = Adw.PreferencesGroup()
        list_group.set_title(f"All Videos ({len(self.items_cache)})")
        self.full_playlist_box.append(list_group)
        
        for idx, item in enumerate(self.items_cache):
            title = item['title']
            uploader = item['uploader']
            pos = idx + 1
            
            if query and query not in title.lower() and query not in uploader.lower():
                continue
                
            row = Adw.ActionRow()
            row.set_title(safe_escape(title))
            row.set_subtitle(safe_escape(f"#{pos} | Channel: {uploader}"))
            
            is_exact = idx in self.exact_lookup and self.items_cache[idx]['id'] not in self.false_positives
            
            # Fuzzy match check that ignores false positives
            is_fuzzy = False
            best_match_idx = None
            best_sim = 0
            if idx in self.fuzzy_lookup:
                active_matches = []
                for other_idx, sim in self.fuzzy_lookup[idx]:
                    id_a = self.items_cache[idx]['id']
                    id_b = self.items_cache[other_idx]['id']
                    pair_key = f"{min(id_a, id_b)}_{max(id_a, id_b)}"
                    if pair_key not in self.false_positives:
                        active_matches.append((other_idx, sim))
                if active_matches:
                    is_fuzzy = True
                    active_matches.sort(key=lambda x: x[1], reverse=True)
                    best_match_idx, best_sim = active_matches[0]
            
            if is_exact:
                row.add_css_class("exact-dup-row")
                badge = Gtk.Label(label="EXACT DUP")
                badge.add_css_class("match-badge")
                badge.add_css_class("badge-exact")
                row.add_suffix(badge)
                
                other_pos = ", ".join(f"#{o + 1}" for o in self.exact_lookup[idx] if self.items_cache[o]['id'] not in self.false_positives)
                row.set_subtitle(safe_escape(f"#{pos} | Channel: {uploader} | Duplicate of: {other_pos}"))
                
            elif is_fuzzy:
                row.add_css_class("fuzzy-dup-row")
                badge = Gtk.Label(label=f"{best_sim*100:.0f}% Similarity")
                badge.add_css_class("match-badge")
                if best_sim >= 0.95:
                    badge.add_css_class("badge-high")
                elif best_sim >= 0.85:
                    badge.add_css_class("badge-medium")
                else:
                    badge.add_css_class("badge-low")
                row.add_suffix(badge)
                
                best_match_title = self.items_cache[best_match_idx]['title']
                best_match_uploader = self.items_cache[best_match_idx]['uploader']
                row.set_subtitle(safe_escape(f"#{pos} | Channel: {uploader} | Highly similar to: #{best_match_idx + 1} (\"{best_match_title}\" by {best_match_uploader})"))
                
            btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            btn_box.set_valign(Gtk.Align.CENTER)
            
            btn = Gtk.Button.new_from_icon_name("web-browser-symbolic")
            btn.set_tooltip_text(f"Open video #{pos} in browser")
            btn.add_css_class("video-btn")
            btn.connect("clicked", lambda b, it=item: webbrowser.open(self.get_open_url(it)))
            btn_box.append(btn)

            if (is_exact or is_fuzzy) and 'playlist_item_id' in item:
                chk = Gtk.CheckButton()
                chk.set_active(idx in self.selected_indices)
                chk.set_valign(Gtk.Align.CENTER)
                chk.connect("toggled", self.on_checkbox_toggled, idx)
                row.add_prefix(chk)
                
                del_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
                del_btn.set_tooltip_text(f"Delete position #{pos} from YouTube playlist")
                del_btn.add_css_class("video-btn")
                del_btn.add_css_class("destructive-action")
                del_btn.connect("clicked", lambda b, idx=idx: self.confirm_and_delete(idx))
                btn_box.append(del_btn)

            if is_exact:
                dismiss_btn = Gtk.Button.new_from_icon_name("list-remove-symbolic")
                dismiss_btn.set_tooltip_text("Dismiss exact duplicate")
                dismiss_btn.add_css_class("video-btn")
                dismiss_btn.add_css_class("destructive-action")
                dismiss_btn.connect("clicked", lambda b, dup_id=item['id']: self.on_dismiss_exact(dup_id))
                btn_box.append(dismiss_btn)
            elif is_fuzzy:
                id_a = item['id']
                id_b = self.items_cache[best_match_idx]['id']
                pair_key = f"{min(id_a, id_b)}_{max(id_a, id_b)}"
                
                dismiss_btn = Gtk.Button.new_from_icon_name("list-remove-symbolic")
                dismiss_btn.set_tooltip_text("Mark match as false positive")
                dismiss_btn.add_css_class("video-btn")
                dismiss_btn.add_css_class("destructive-action")
                dismiss_btn.connect("clicked", lambda b, key=pair_key: self.on_dismiss_fuzzy(key))
                btn_box.append(dismiss_btn)
                
            list_group.add(row)

    def update_bulk_status(self):
        """Update the label and sensitive states of bulk action buttons."""
        count = len(self.selected_indices)
        self.bulk_status_label.set_text(f"{count} videos selected")
        self.delete_selected_btn.set_sensitive(count > 0)

    def on_checkbox_toggled(self, checkbox, idx):
        active = checkbox.get_active()
        if active:
            self.selected_indices.add(idx)
        else:
            self.selected_indices.discard(idx)
        self.update_bulk_status()

    def on_deselect_all_clicked(self, button):
        self.selected_indices.clear()
        self.update_bulk_status()
        self.render_results()
        self.render_full_playlist()

    def on_select_redundant_clicked(self, button):
        self.selected_indices.clear()
        
        # 1. Select redundant exact duplicates (all except the first one in each group)
        for dup in self.exact_dups_cache:
            if dup['id'] in self.false_positives:
                continue
            occs = dup['occurrences']
            if len(occs) > 1:
                # Add all except the first one
                for idx in occs[1:]:
                    self.selected_indices.add(idx)
                    
        # 2. Select redundant fuzzy duplicates
        # Since fuzzy duplicates are pairs, we keep video_a and select video_b,
        # unless video_a is already selected for deletion, or we already processed this song.
        kept_songs = set()
        for pair in self.fuzzy_dups_cache:
            id_a = pair['video_a']['id']
            id_b = pair['video_b']['id']
            pair_key = f"{min(id_a, id_b)}_{max(id_a, id_b)}"
            if pair_key in self.false_positives:
                continue
                
            idx_a = pair['video_a']['original_index']
            idx_b = pair['video_b']['original_index']
            
            # If neither is already in selected_indices
            if idx_a not in self.selected_indices and idx_b not in self.selected_indices:
                # If we haven't already kept the first video, select the second one
                if id_a not in kept_songs:
                    self.selected_indices.add(idx_b)
                    kept_songs.add(id_a)
                else:
                    # If we already kept it, select both? No, if we kept one, we should delete the other occurrences.
                    self.selected_indices.add(idx_a)
                    self.selected_indices.add(idx_b)

        self.update_bulk_status()
        self.render_results()
        self.render_full_playlist()

    def on_delete_selected_clicked(self, button):
        count = len(self.selected_indices)
        if count == 0:
            return
            
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading="Delete Selected Videos?",
            body=f"Are you sure you want to delete {count} selected videos from your YouTube playlist?"
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete All")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        
        def on_response(d, response_id):
            d.destroy()
            if response_id == "delete":
                self.delete_selected_thread()
                
        dialog.connect("response", on_response)
        dialog.present()

    def delete_selected_thread(self):
        self.set_busy(True)
        self.status_label.set_text("Initializing bulk deletion...")
        
        threading.Thread(
            target=self.run_bulk_delete_thread,
            daemon=True
        ).start()

    def run_bulk_delete_thread(self):
        # We need to delete the selected items.
        # CRITICAL: We must delete items in reverse order of their playlist index!
        indices_to_delete = sorted(list(self.selected_indices), reverse=True)
        total = len(indices_to_delete)
        deleted_count = 0
        failed_count = 0
        error_msg = ""
        
        creds = self.get_oauth_creds()
        if not creds:
            GLib.idle_add(self.on_bulk_delete_failed, "Not connected to YouTube account.")
            return
            
        from yt_duplicate_checker.core import delete_playlist_item_api
        
        for i, idx in enumerate(indices_to_delete):
            if idx >= len(self.items_cache):
                continue
                
            item = self.items_cache[idx]
            playlist_item_id = item.get('playlist_item_id')
            title = item.get('title', 'Unknown Title')
            
            GLib.idle_add(self.update_status, f"Deleting ({i+1}/{total}): {title}...")
            
            try:
                if playlist_item_id:
                    delete_playlist_item_api(playlist_item_id, creds)
                # Remove from local cache
                self.items_cache.pop(idx)
                deleted_count += 1
            except Exception as e:
                print(f"Failed to delete item at index {idx}: {e}", file=sys.stderr)
                failed_count += 1
                error_msg = str(e)
                
        # Re-index remaining items
        for i, item in enumerate(self.items_cache):
            item['original_index'] = i
            
        # Re-run duplicate detection on remaining items
        threshold = self.threshold_adj.get_value()
        exact_dups, fuzzy_dups = find_duplicates(self.items_cache, threshold)
        
        GLib.idle_add(self.on_bulk_delete_finished, deleted_count, failed_count, error_msg, exact_dups, fuzzy_dups)

    def on_bulk_delete_finished(self, deleted_count, failed_count, error_msg, exact_dups, fuzzy_dups):
        self.set_busy(False)
        self.selected_indices.clear()
        self.update_bulk_status()
        
        if failed_count > 0:
            self.status_label.set_text(f"Bulk deletion finished. Deleted {deleted_count}, failed {failed_count}.")
            self.show_message_dialog(
                "Bulk Deletion Finished with Errors",
                f"Successfully deleted {deleted_count} items.\nFailed to delete {failed_count} items.\nLast error: {error_msg}"
            )
        else:
            self.status_label.set_text(f"Successfully deleted {deleted_count} items.")
            self.show_message_dialog(
                "Bulk Deletion Complete",
                f"Successfully deleted all {deleted_count} selected items."
            )
            
        # Re-render UI
        self.show_results(self.items_cache, exact_dups, fuzzy_dups)

    def on_bulk_delete_failed(self, error):
        self.set_busy(False)
        self.status_label.set_text("Bulk deletion failed.")
        self.show_message_dialog("Bulk Deletion Failed", error)

    def on_remix_filter_clicked(self, button):
        current_text = self.full_search_row.get_text().strip().lower()
        if current_text == "remix":
            self.full_search_row.set_text("")
            button.set_label("Show Remixes")
        else:
            self.full_search_row.set_text("remix")
            button.set_label("Clear Filter")


class DuplicateCheckerApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="org.gnome.YoutubePlaylistDuplicateChecker")
        self.connect("activate", self.on_activate)

    def on_activate(self, app):
        win = DuplicateCheckerWindow(application=app)
        win.present()

