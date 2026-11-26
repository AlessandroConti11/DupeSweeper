# The extensions of the image files.
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".ico"}
# The extensions of the image files that Tk can load natively, without any conversion.
TK_NATIVE_IMAGE_EXTS = {".png", ".gif", ".ppm", ".pgm"}
# The extensions of the text files, including plain text, markup, configuration and source code files.
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".css", ".js", ".py",
    ".log", ".ini", ".cfg", ".conf", ".yml", ".yaml", ".toml", ".sql", ".sh", ".bat",
    ".c", ".h", ".cpp", ".java", ".ts", ".rtf", ".srt",
}
# The extensions of the PDF files.
PDF_EXTS = {".pdf"}
# The extensions of the modern Office files (Word, Excel and PowerPoint, OOXML based).
OFFICE_EXTS = {".docx", ".docm", ".xlsx", ".xlsm", ".pptx", ".pptm"}
# The extensions of the legacy Office files (Word, Excel and PowerPoint, binary formats).
OLD_OFFICE_EXTS = {".doc", ".xls", ".ppt"}
# The extensions of the archive and compressed files.
ARCHIVE_EXTS = {".zip", ".tar", ".tgz", ".gz", ".bz2", ".xz"}
# The extensions of the audio files.
AUDIO_EXTS = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aif", ".aiff"}
# The extensions of the video files.
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v", ".mpeg", ".mpg"}
 
# The filter presets, mapping each internal preset key (independent of the language saved in the JSON) to the set of extensions it selects, or to None when no filtering is applied.
FILTER_PRESETS = {
    "all": None,
    "pdf": PDF_EXTS,
    "images": IMAGE_EXTS,
    "office": OFFICE_EXTS | OLD_OFFICE_EXTS,
    "text": TEXT_EXTS,
    "audio": AUDIO_EXTS,
    "video": VIDEO_EXTS,
    "archives": ARCHIVE_EXTS,
}
# The maximum number of characters shown in the content preview of a file.
PREVIEW_CHARS = 6000