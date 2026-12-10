# RC72 makes Open folder work per chat in the OS file explorer

Every web chat now carries its own project folder, and its Open-folder button opens that chat's folder in Windows Explorer, macOS Finder, or the Linux file manager (xdg-open/gio/kde-open). Chats without a typed folder fall back to the configured default project or workspace, paths expand `~` and environment variables, and restored drafts keep their folder in sync.
