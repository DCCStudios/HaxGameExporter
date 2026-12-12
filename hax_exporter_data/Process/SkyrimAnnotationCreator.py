"""
Skyrim Animation Annotation Creator
Compatible with Maya 2025 (Python 3, PySide6) and Maya 2022- (Python 2, PySide2)

This module provides a tool for creating timeline bookmarks/annotations
for Skyrim HKX animations. Annotations are embedded into HKX files using hkanno64.

Can be used standalone or called from ExportProcess_Skyrim.
"""

from __future__ import print_function
import os
import json
import math
import re
import subprocess
import sys
import traceback

# Maya imports
import maya.cmds as cmds
import maya.mel as mel

# PySide compatibility
try:
    from PySide6 import QtCore, QtGui, QtWidgets
    PYSIDE_VERSION = 6
except ImportError:
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        PYSIDE_VERSION = 2
    except ImportError:
        PYSIDE_VERSION = None


# ============================================================================
# ANNOTATION PRESETS
# ============================================================================

ANNOTATION_PRESETS = {
    # Locomotion Presets
    "Walk Cycle": {
        "description": "Standard walking animation with footsteps",
        "annotations": [
            {"position": "frameX", "text": "FootLeft"},
            {"position": "frameX2", "text": "FootRight"},
        ]
    },
    "Run Cycle": {
        "description": "Running animation with footsteps",
        "annotations": [
            {"position": "frameX", "text": "FootLeft"},
            {"position": "frameX2", "text": "FootRight"},
        ]
    },
    "Sprint Cycle": {
        "description": "Sprinting animation with footsteps",
        "annotations": [
            {"position": "frameX", "text": "FootLeft"},
            {"position": "frameX2", "text": "FootRight"},
        ]
    },
    "Sneak Walk": {
        "description": "Sneaking walk with scuff sounds",
        "annotations": [
            {"position": "frameX", "text": "FootScuffLeft"},
            {"position": "frameX2", "text": "FootScuffRight"},
        ]
    },
    
    # Combat Presets
    "Weapon Swing": {
        "description": "Melee weapon swing animation",
        "annotations": [
            {"position": "frameX", "text": "weaponSwing"},
            {"position": "frameX2", "text": "SoundPlay.WPNSwingBlade"},
        ]
    },
    "Weapon Draw": {
        "description": "Draw weapon from sheath",
        "annotations": [
            {"position": "frameX", "text": "weaponDraw"},
        ]
    },
    "Weapon Sheathe": {
        "description": "Sheathe weapon",
        "annotations": [
            {"position": "frameX", "text": "weaponSheathe"},
        ]
    },
    "Block Start": {
        "description": "Start blocking with shield/weapon",
        "annotations": [
            {"position": "frameX", "text": "blockStart"},
        ]
    },
    "Block Stop": {
        "description": "Stop blocking",
        "annotations": [
            {"position": "frameX", "text": "blockStop"},
        ]
    },
    "Bow Draw": {
        "description": "Draw bow string",
        "annotations": [
            {"position": "frameX", "text": "bowDraw"},
        ]
    },
    "Bow Release": {
        "description": "Release arrow",
        "annotations": [
            {"position": "frameX", "text": "bowRelease"},
        ]
    },
    
    # MCO/DAR Style
    "MCO Attack": {
        "description": "MCO-style melee attack",
        "annotations": [
            {"position": "frame0", "text": "MCO_WinOpen"},
            {"position": "frameX", "text": "MCO_AttackInitiate"},
            {"position": "frameX2", "text": "MCO_WinClose"},
            {"position": "frameLast", "text": "MCO_Recovery"},
        ]
    },
    "MCO Combo": {
        "description": "MCO combo attack transition",
        "annotations": [
            {"position": "frame0", "text": "MCO_WinOpen"},
            {"position": "frameX", "text": "MCO_AttackInitiate"},
            {"position": "frameX2", "text": "MCO_TransitionOpen"},
            {"position": "frameX3", "text": "MCO_WinClose"},
        ]
    },
    
    # Interaction Presets
    "Pickup Item": {
        "description": "Pick up item from ground",
        "annotations": [
            {"position": "frameX", "text": "Grab"},
        ]
    },
    "Activate": {
        "description": "Activate object (lever, button, etc.)",
        "annotations": [
            {"position": "frameX", "text": "Activate"},
        ]
    },
    
    # Magic Presets
    "Cast Start": {
        "description": "Start casting spell",
        "annotations": [
            {"position": "frameX", "text": "CastStart"},
        ]
    },
    "Cast Release": {
        "description": "Release spell",
        "annotations": [
            {"position": "frameX", "text": "CastRelease"},
        ]
    },
    
    # Custom Sound
    "Custom Sound": {
        "description": "Play a custom sound file",
        "annotations": [
            {"position": "frameX", "text": "SoundPlay.YourSoundHere"},
        ]
    },
}


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def log_message(message):
    """Log a message - prints to Script Editor"""
    msg = "[Skyrim Annotations] " + str(message)
    print(msg)
    # Force flush to ensure it shows immediately
    sys.stdout.flush()


def get_custom_presets_dir():
    """Get the path to custom annotation presets directory"""
    user_docs = os.path.expanduser("~")
    return os.path.join(user_docs, "Documents", "maya", "scripts", "skyrim_annotation_presets")


def load_custom_presets():
    """Load custom annotation presets from JSON files"""
    custom_presets = {}
    presets_dir = get_custom_presets_dir()
    
    if not os.path.exists(presets_dir):
        try:
            os.makedirs(presets_dir)
        except:
            pass
        return custom_presets
    
    for filename in os.listdir(presets_dir):
        if filename.endswith(".json"):
            try:
                filepath = os.path.join(presets_dir, filename)
                with open(filepath, 'r') as f:
                    preset_data = json.load(f)
                preset_name = os.path.splitext(filename)[0]
                custom_presets[preset_name] = preset_data
            except Exception as e:
                log_message("Error loading preset %s: %s" % (filename, str(e)))
    
    return custom_presets


def save_custom_preset(name, preset_data):
    """Save a custom preset to JSON file"""
    presets_dir = get_custom_presets_dir()
    if not os.path.exists(presets_dir):
        os.makedirs(presets_dir)
    
    filepath = os.path.join(presets_dir, "%s.json" % name)
    with open(filepath, 'w') as f:
        json.dump(preset_data, f, indent=4)
    
    return filepath


def delete_custom_preset(name):
    """Delete a custom preset file"""
    filepath = os.path.join(get_custom_presets_dir(), "%s.json" % name)
    if os.path.exists(filepath):
        os.remove(filepath)
        return True
    return False


# Position strings used by presets. One base, optionally followed by +N or -N.
# All numbers are 30 fps frames; they are scaled to the scene frame rate.
#   frame0, frame1, frameN   N frames after the first frame of the timeline
#   frameX, frameX2, frameX3 the Frame X / X2 / X3 fields of the dialog
#   frameLast                the last frame of the timeline
#   everyN[:M[:S]]           one every N frames from frame0+S up to frameLast-M (M defaults to 2)
_POSITION_RE = re.compile(r"^(framex3|framex2|framex|framelast|frame\d+)\s*(?:([+-])\s*(\d+))?$", re.IGNORECASE)
_EVERY_RE = re.compile(r"^every(\d+)(?::(\d+))?(?::(\d+))?$", re.IGNORECASE)


BASELINE_FPS = 30.0


def _round_frame(value):
    """Nearest whole frame, halves rounded up (also for negative offsets)."""
    return int(math.floor(value + 0.5))


def resolve_position(position, start_frame, end_frame, frame_x=0, frame_x2=0, frame_x3=0, fps_scale=1.0):
    """
    Turn a preset position string into a list of timeline frames.

    Every frame number in a position (Frame X / X2 / X3, frameN, +N / -N and
    the everyN step, margin and start) is a 30 fps frame. fps_scale is scene
    fps / 30, so in a 60 fps scene frameX = 5 lands 10 frames after the start.
    start_frame and end_frame are scene frames and are not scaled. Results
    are rounded to whole scene frames; at 30 fps nothing changes.

    Returns None when the string is not a known position, so callers can
    report it instead of silently dropping the event on the first frame.
    """
    text = str(position).strip()
    scale = float(fps_scale) if fps_scale else 1.0

    m = _EVERY_RE.match(text)
    if m:
        step = max(1, int(m.group(1))) * scale
        margin = (int(m.group(2)) if m.group(2) else 2) * scale
        offset = (int(m.group(3)) if m.group(3) else 0) * scale
        limit = end_frame - margin + 1e-6
        frames = []
        k = 0
        while True:
            exact = start_frame + offset + k * step
            if exact > limit:
                break
            frame = start_frame + _round_frame(offset + k * step)
            if not frames or frame != frames[-1]:
                frames.append(frame)
            k += 1
        return frames

    m = _POSITION_RE.match(text)
    if not m:
        return None

    delta = 0
    if m.group(2):
        delta = int(m.group(3)) if m.group(2) == "+" else -int(m.group(3))

    base = m.group(1).lower()
    if base == "framelast":
        return [end_frame + _round_frame(delta * scale)]
    if base == "framex":
        offset30 = frame_x
    elif base == "framex2":
        offset30 = frame_x2
    elif base == "framex3":
        offset30 = frame_x3
    else:
        # frame0, frame1, frameN
        offset30 = int(base[5:])
    return [start_frame + _round_frame((offset30 + delta) * scale)]


def sort_annotations_by_frame(annotations, start_frame, end_frame, frame_x=0, frame_x2=0, frame_x3=0, fps_scale=1.0):
    """
    Return the annotations ordered by the timeline frame each position resolves to.

    everyN rows sort by their first frame. Invalid or empty positions go to the
    end. The sort is stable, so rows on the same frame keep their order. The
    order depends on the Frame X / X2 / X3 values, since frameX+3 may land
    before or after frameX2.
    """
    def key(item):
        index, anno = item
        frames = resolve_position(anno.get("position", ""), start_frame, end_frame,
                                  frame_x, frame_x2, frame_x3, fps_scale)
        if not frames:
            return (1, 0, index)
        return (0, frames[0], index)
    return [anno for _i, anno in sorted(enumerate(annotations), key=key)]


def scene_fps():
    """Frames per second of the current scene, or 30 when it cannot be read."""
    try:
        fps = float(mel.eval('currentTimeUnitToFPS'))
        if fps > 0:
            return fps
    except Exception:
        pass
    return BASELINE_FPS


def is_valid_position(position):
    """True when resolve_position understands the string."""
    return resolve_position(position, 0, 100) is not None


POSITION_FORMATS_HELP = (
    "frame0, frame1, frameN, frameX, frameX2, frameX3, frameLast, each with an optional +N or -N "
    "(frameX+2, frameX2-3, frameX3+15, frameLast-5), and everyN, everyN:M, everyN:M:S "
    "(one every N frames up to frameLast-2 or frameLast-M, starting at frame0+S)"
)


def _fmt_frame(value):
    """Frame number without a trailing .0."""
    value = float(value)
    return str(int(value)) if value.is_integer() else "%g" % value


def _html(text):
    """Escape text for the preset info panel."""
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def _set_closable_dialog_flags(widget):
    """
    Title bar with a working close button and no '?' help button.

    windowFlags() & ~WindowContextHelpButtonHint also drops
    WindowCloseButtonHint under PySide6, which greys out the X on Windows,
    so the flags are set explicitly instead.
    """
    widget.setWindowFlags(QtCore.Qt.Dialog | QtCore.Qt.WindowTitleHint |
                          QtCore.Qt.WindowSystemMenuHint | QtCore.Qt.WindowCloseButtonHint)


def notify(message):
    """Viewport message; quiet when Maya has no viewport (batch)."""
    try:
        cmds.inViewMessage(assistMessage=message, position='topCenter', fade=True, fadeOutTime=2000)
    except Exception:
        log_message(message)


def get_maya_bookmarks():
    """
    Get all timeline bookmarks from Maya.
    Based on the approach from Bookmark_Creator.py
    """
    bookmarks = []
    
    log_message("Searching for timeline bookmarks...")
    
    # Method 1: Try Maya 2025+ timeSliderBookmark plugin
    try:
        # Check if plugin is loaded
        plugin_loaded = False
        try:
            plugin_loaded = cmds.pluginInfo("timeSliderBookmark", query=True, loaded=True)
        except:
            pass
        
        log_message("  timeSliderBookmark plugin loaded: %s" % plugin_loaded)
        
        # Try to load if not loaded
        if not plugin_loaded:
            try:
                cmds.loadPlugin("timeSliderBookmark")
                plugin_loaded = True
                log_message("  Loaded timeSliderBookmark plugin")
            except:
                log_message("  Could not load timeSliderBookmark plugin")
        
        if plugin_loaded:
            try:
                # Import the timeSliderBookmark module
                from maya.plugin.timeSliderBookmark import timeSliderBookmark as tsbm
                
                # Get all bookmark node names
                bookmark_names = tsbm.getAllBookmarks()
                log_message("  getAllBookmarks() returned %d items" % (len(bookmark_names) if bookmark_names else 0))
                
                if bookmark_names:
                    for bm_node in bookmark_names:
                        try:
                            log_message("    Processing bookmark node: '%s'" % bm_node)
                            
                            # Method 1: Use getBookmarkStartEnd if available
                            if hasattr(tsbm, 'getBookmarkStartEnd'):
                                try:
                                    start_end = tsbm.getBookmarkStartEnd(bm_node)
                                    log_message("      getBookmarkStartEnd returned: %s" % str(start_end))
                                    if start_end and len(start_end) >= 1:
                                        bm_frame = start_end[0]  # start frame
                                        # Get the bookmark's name/comment attribute
                                        bm_text = bm_node  # Default to node name
                                        if cmds.objExists(bm_node):
                                            if cmds.attributeQuery("name", node=bm_node, exists=True):
                                                bm_text = cmds.getAttr(bm_node + ".name") or bm_node
                                            elif cmds.attributeQuery("comment", node=bm_node, exists=True):
                                                bm_text = cmds.getAttr(bm_node + ".comment") or bm_node
                                        bookmarks.append({'frame': float(bm_frame), 'text': str(bm_text)})
                                        log_message("      -> Added: frame=%s, text='%s'" % (bm_frame, bm_text))
                                        continue
                                except Exception as e:
                                    log_message("      getBookmarkStartEnd error: %s" % str(e))
                            
                            # Method 2: Query the Maya node directly
                            if cmds.objExists(bm_node):
                                log_message("      Node exists, querying attributes...")
                                
                                # List all attributes to find the right ones
                                attrs = cmds.listAttr(bm_node)
                                log_message("      Available attrs: %s" % [a for a in attrs if not a.startswith('_')][:20])
                                
                                bm_frame = None
                                bm_text = bm_node
                                
                                # Try different attribute names for the frame
                                for attr in ['timeRangeStart', 'startFrame', 'start', 'time']:
                                    if cmds.attributeQuery(attr, node=bm_node, exists=True):
                                        bm_frame = cmds.getAttr(bm_node + "." + attr)
                                        log_message("      Found frame via '%s': %s" % (attr, bm_frame))
                                        break
                                
                                # Try different attribute names for the text/name
                                for attr in ['name', 'comment', 'label', 'text', 'annotation']:
                                    if cmds.attributeQuery(attr, node=bm_node, exists=True):
                                        val = cmds.getAttr(bm_node + "." + attr)
                                        if val:
                                            bm_text = val
                                            log_message("      Found text via '%s': %s" % (attr, bm_text))
                                            break
                                
                                if bm_frame is not None:
                                    bookmarks.append({'frame': float(bm_frame), 'text': str(bm_text)})
                                    log_message("      -> Added: frame=%s, text='%s'" % (bm_frame, bm_text))
                                else:
                                    log_message("      Could not find frame attribute")
                            else:
                                log_message("      Node does not exist in scene")
                                    
                        except Exception as e:
                            log_message("      Error: %s" % str(e))
                            continue
                    
                    if bookmarks:
                        log_message("  Found %d bookmarks via timeSliderBookmark" % len(bookmarks))
                        return bookmarks
                    else:
                        log_message("  Could not extract data from bookmark nodes")
                else:
                    log_message("  No bookmarks returned from getAllBookmarks()")
                    
            except ImportError as e:
                log_message("  Could not import timeSliderBookmark API: %s" % str(e))
            except Exception as e:
                log_message("  Error using timeSliderBookmark API: %s" % str(e))
                log_message("  Traceback: %s" % traceback.format_exc())
                
    except Exception as e:
        log_message("  Error with timeSliderBookmark plugin: %s" % str(e))
    
    # Method 2: Try MEL timeline annotations (older Maya / fallback)
    log_message("  Trying MEL timeline annotations fallback...")
    try:
        timeline_control = mel.eval('$temp=$gPlayBackSlider')
        
        try:
            # Query annotations from timeline control
            annotations = mel.eval('timeControl -q -ann %s' % timeline_control)
            
            if annotations and len(annotations) > 0:
                log_message("    MEL returned %d annotation items" % len(annotations))
                # Annotations come in pairs: [frame1, text1, frame2, text2, ...]
                for i in range(0, len(annotations), 2):
                    if i + 1 < len(annotations):
                        frame = float(annotations[i])
                        text = str(annotations[i + 1])
                        bookmarks.append({'frame': frame, 'text': text})
                        log_message("    Found annotation: frame=%s, text='%s'" % (frame, text))
            else:
                log_message("    No MEL annotations found")
        except Exception as e:
            log_message("    MEL annotation query error: %s" % str(e))
            
    except Exception as e:
        log_message("  MEL fallback error: %s" % str(e))
    
    log_message("  Total bookmarks found: %d" % len(bookmarks))
    return bookmarks


def create_maya_bookmark(frame, text):
    """Create a bookmark on Maya's timeline"""
    log_message("Creating bookmark: frame=%s, text='%s'" % (frame, text))
    
    try:
        # Try Maya 2025+ timeSliderBookmark plugin
        plugin_loaded = False
        try:
            plugin_loaded = cmds.pluginInfo("timeSliderBookmark", query=True, loaded=True)
        except:
            pass
        
        if not plugin_loaded:
            try:
                cmds.loadPlugin("timeSliderBookmark")
                plugin_loaded = True
                log_message("  Loaded timeSliderBookmark plugin")
            except Exception as e:
                log_message("  Could not load plugin: %s" % str(e))
        
        if plugin_loaded:
            try:
                from maya.plugin.timeSliderBookmark.timeSliderBookmark import createBookmark
                createBookmark(name=text, start=frame, stop=frame, color=(1, 0.8, 0))
                log_message("  Created bookmark via timeSliderBookmark API")
                return True
            except Exception as e:
                log_message("  timeSliderBookmark API error: %s" % str(e))
        
        # Fallback: MEL timeline annotation
        log_message("  Trying MEL fallback...")
        timeline_control = mel.eval('$temp=$gPlayBackSlider')
        mel.eval('timeControl -e -ann "%s" -at %f %s' % (text, frame, timeline_control))
        log_message("  Created annotation via MEL")
        return True
        
    except Exception as e:
        log_message("Error creating bookmark: %s" % str(e))
        return False


def clear_maya_bookmarks():
    """Clear all timeline bookmarks from Maya"""
    try:
        # Try Maya 2025+ timeSliderBookmark plugin
        if cmds.pluginInfo("timeSliderBookmark", query=True, loaded=True):
            try:
                from maya.plugin.timeSliderBookmark.timeSliderBookmark import getAllBookmarks, deleteBookmark
                bookmarks = getAllBookmarks()
                
                for bm in bookmarks:
                    try:
                        if hasattr(bm, 'name'):
                            deleteBookmark(bm.name)
                        elif isinstance(bm, dict) and 'name' in bm:
                            deleteBookmark(bm['name'])
                        elif isinstance(bm, str):
                            deleteBookmark(bm)
                    except:
                        continue
                return True
            except:
                pass
    except:
        pass
    
    return False


def debug_bookmarks():
    """
    Debug function - call this from Maya's Script Editor to test bookmark detection.
    Usage: import SkyrimAnnotationCreator; SkyrimAnnotationCreator.debug_bookmarks()
    """
    log_message("=" * 60)
    log_message("DEBUG: Testing bookmark detection")
    log_message("=" * 60)
    
    bookmarks = get_maya_bookmarks()
    
    log_message("")
    log_message("RESULT: Found %d bookmarks" % len(bookmarks))
    for i, bm in enumerate(bookmarks):
        log_message("  %d. Frame %s: '%s'" % (i+1, bm['frame'], bm['text']))
    
    log_message("=" * 60)
    
    # Also show a Maya warning so it's visible
    if bookmarks:
        cmds.warning("Found %d bookmarks - check Script Editor for details" % len(bookmarks))
    else:
        cmds.warning("No bookmarks found - check Script Editor for debug info")
    
    return bookmarks


def embed_annotations_in_hkx(hkx_path, fps, hkanno_path):
    """
    Embed Maya timeline bookmarks as annotations in the HKX file using hkanno64.
    
    Args:
        hkx_path: Path to the HKX file
        fps: Frames per second of the animation
        hkanno_path: Path to folder containing hkanno64.exe
    
    Returns:
        True if successful, False otherwise
    """
    log_message("=" * 50)
    log_message("EMBEDDING ANNOTATIONS")
    log_message("=" * 50)
    log_message("  HKX path: %s" % hkx_path)
    log_message("  FPS: %s" % fps)
    log_message("  hkanno path: %s" % hkanno_path)
    
    if not hkanno_path:
        log_message("Skipping: hkanno64 path not set")
        return False
    
    hkanno_exe = os.path.join(hkanno_path, "hkanno64.exe")
    if not os.path.exists(hkanno_exe):
        log_message("Skipping: hkanno64.exe not found at %s" % hkanno_exe)
        return False
    
    log_message("  hkanno64.exe found: %s" % hkanno_exe)
    
    # Get timeline bookmarks from Maya
    log_message("")
    bookmarks = get_maya_bookmarks()
    
    if not bookmarks:
        log_message("")
        log_message("No timeline bookmarks found to embed")
        log_message("Use the Annotation Creator to add bookmarks, or add them manually in Maya's timeline")
        return False
    
    log_message("Found %d timeline bookmarks to embed" % len(bookmarks))
    
    # Get animation start frame for offset calculation
    start_frame = cmds.playbackOptions(query=True, minTime=True)
    
    # Create anno.txt file
    anno_path = hkx_path.replace(".hkx", "_anno.txt")
    
    try:
        with open(anno_path, 'w') as f:
            f.write("# Maya timeline bookmarks\n")
            f.write("# Embedded by Skyrim HKX Exporter\n")
            
            for bm in sorted(bookmarks, key=lambda x: x['frame']):
                # Convert frame to time in seconds
                # Offset by start frame so annotations align with exported animation
                frame = bm['frame'] - start_frame
                time_seconds = frame / float(fps)
                
                # Ensure non-negative time
                if time_seconds < 0:
                    time_seconds = 0
                
                f.write("%f %s\n" % (time_seconds, bm['text']))
                log_message("  %.3fs: %s" % (time_seconds, bm['text']))
        
        # Run hkanno64 to update the HKX
        log_message("Running hkanno64 to embed annotations...")
        
        cmd = [hkanno_exe, "update", "-i", anno_path, hkx_path]
        
        startupinfo = None
        if sys.platform == 'win32':
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=hkanno_path,
            startupinfo=startupinfo,
            timeout=30
        )
        
        if result.returncode == 0:
            log_message("✓ Annotations embedded successfully")
            # Clean up anno.txt
            try:
                os.remove(anno_path)
            except:
                pass
            return True
        else:
            log_message("✗ hkanno64 failed: %s" % (result.stderr or result.stdout or "Unknown error"))
            return False
            
    except Exception as e:
        log_message("✗ Error embedding annotations: %s" % str(e))
        return False


# ============================================================================
# ANNOTATION CREATOR DIALOG
# ============================================================================

# ============================================================================
# ANNOTATION REFERENCE
# ============================================================================

REFERENCE_FILE = "skyrim_annotation_reference.json"
REFERENCE_CATEGORIES = ["Vanilla", "MCO", "Precision", "Payload Interpreter", "Move To Attacker",
                        "Misc"]


def _module_dir():
    return os.path.dirname(os.path.abspath(__file__))


def load_annotation_reference():
    """
    Load the reference data that sits next to this module.

    Returns (categories, vanilla_events): categories maps a category name to
    {"intro": str, "entries": [entry, ...]}, vanilla_events is the full name
    list from the vanilla events text file (may be empty).
    """
    categories = {}
    vanilla_events = []
    path = os.path.join(_module_dir(), REFERENCE_FILE)
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        log_message("Could not read %s: %s" % (path, str(e)))
        return categories, vanilla_events
    for cat in data.get("categories", []):
        categories[cat.get("name", "?")] = {
            "intro": cat.get("intro", ""),
            "entries": list(cat.get("entries", [])),
        }
    events_name = data.get("vanilla_events_file", "")
    if events_name:
        events_path = os.path.join(_module_dir(), events_name)
        try:
            with open(events_path, 'r', encoding='utf-8', errors='replace') as f:
                vanilla_events = [line.strip() for line in f if line.strip()]
        except Exception as e:
            log_message("Could not read %s: %s" % (events_path, str(e)))
    return categories, vanilla_events


def apply_reference_entry(current_text, entry):
    """
    Text for the manual annotation field after using a reference entry.

    'event' replaces the field. 'param' appends a Precision payload parameter
    (with '.' after the event when there is no payload yet, '|' otherwise; an
    empty field starts a Collision_Add.Node(WEAPON) line). 'payload' appends a
    Payload Interpreter instruction the same way, starting a PIE. line when
    the field is empty.
    """
    current = (current_text or "").strip()
    insert = entry.get("insert") or entry.get("example") or entry.get("name", "")
    mode = entry.get("mode", "event")
    if mode == "param":
        if not current:
            current = "Collision_Add.Node(WEAPON)"
            if insert.startswith("Node("):
                return "Collision_Add." + insert
        return current + ("|" if "." in current else ".") + insert
    if mode == "payload":
        if not current:
            return "PIE." + insert
        if "." in current:
            # already carries a payload: a second instruction needs its own line
            return "PIE." + insert
        return current + "." + insert
    return insert


def _summary(text):
    """First sentence of a description for the table column."""
    text = (text or "").strip()
    for end in (". ", ".\n"):
        i = text.find(end)
        if i != -1:
            return text[:i + 1]
    return text


class AnnotationReferenceDialog(QtWidgets.QDialog):
    """Browsable list of known annotations with what they do."""

    def __init__(self, creator=None, parent=None):
        super(AnnotationReferenceDialog, self).__init__(parent)
        self.creator = creator
        self.setWindowTitle("Annotation Reference")
        self.setMinimumSize(640, 560)
        self.resize(760, 720)
        _set_closable_dialog_flags(self)
        self.categories, self.vanilla_events = load_annotation_reference()
        self.current_category = REFERENCE_CATEGORIES[0]
        self._rows = []
        self._build_ui()
        self.show_category(self.current_category)

    def _build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)

        # category buttons
        cat_layout = QtWidgets.QHBoxLayout()
        self.category_group = QtWidgets.QButtonGroup(self)
        self.category_group.setExclusive(True)
        self.category_buttons = {}
        for name in REFERENCE_CATEGORIES:
            btn = QtWidgets.QPushButton(name)
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, n=name: self.show_category(n))
            self.category_group.addButton(btn)
            self.category_buttons[name] = btn
            cat_layout.addWidget(btn)
        layout.addLayout(cat_layout)

        self.intro_label = QtWidgets.QLabel("")
        self.intro_label.setWordWrap(True)
        self.intro_label.setStyleSheet("color: #c8c8c8;")
        layout.addWidget(self.intro_label)

        # search
        search_layout = QtWidgets.QHBoxLayout()
        search_layout.addWidget(QtWidgets.QLabel("Search:"))
        self.search_edit = QtWidgets.QLineEdit()
        self.search_edit.setPlaceholderText("Filter by name or description...")
        self.search_edit.textChanged.connect(self.refresh_table)
        search_layout.addWidget(self.search_edit, 1)
        self.all_categories_check = QtWidgets.QCheckBox("All categories")
        self.all_categories_check.toggled.connect(self.refresh_table)
        search_layout.addWidget(self.all_categories_check)
        layout.addLayout(search_layout)

        self.full_vanilla_check = QtWidgets.QCheckBox(
            "Show full vanilla event list (%d names, no descriptions)" % len(self.vanilla_events))
        self.full_vanilla_check.setEnabled(bool(self.vanilla_events))
        self.full_vanilla_check.toggled.connect(self.refresh_table)
        layout.addWidget(self.full_vanilla_check)

        # table
        self.table = QtWidgets.QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Annotation", "Category", "What it does"])
        self.table.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.Stretch)
        self.table.setColumnWidth(0, 230)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self.show_details)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.use_selected())
        layout.addWidget(self.table, 3)

        # details
        self.details = QtWidgets.QTextBrowser()
        self.details.setStyleSheet("background-color: #2A2A2A; color: #E0E0E0;")
        self.details.setMinimumHeight(120)
        layout.addWidget(self.details, 2)

        # buttons
        btn_layout = QtWidgets.QHBoxLayout()
        self.copy_btn = QtWidgets.QPushButton("Copy")
        self.copy_btn.setToolTip("Copy the example text to the clipboard")
        self.copy_btn.clicked.connect(self.copy_selected)
        btn_layout.addWidget(self.copy_btn)
        self.use_btn = QtWidgets.QPushButton("Use in Manual Field")
        self.use_btn.setToolTip("Put this annotation in the creator's manual annotation field "
                                "(parameters and payloads are appended). Double-click a row does the same.")
        self.use_btn.clicked.connect(self.use_selected)
        self.use_btn.setEnabled(self.creator is not None)
        btn_layout.addWidget(self.use_btn)
        btn_layout.addStretch()
        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)

    # ------------------------------------------------------------------ data
    def show_category(self, name):
        self.current_category = name
        btn = self.category_buttons.get(name)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
        intro = self.categories.get(name, {}).get("intro", "")
        if not self.categories:
            intro = "Reference data not found: %s next to SkyrimAnnotationCreator.py" % REFERENCE_FILE
        self.intro_label.setText(intro)
        self.full_vanilla_check.setVisible(name == "Vanilla")
        self.refresh_table()

    def _visible_entries(self):
        """(category, entry) pairs for the current filters."""
        if self.all_categories_check.isChecked():
            names = REFERENCE_CATEGORIES
        else:
            names = [self.current_category]
        rows = []
        for cat in names:
            for entry in self.categories.get(cat, {}).get("entries", []):
                rows.append((cat, entry))
        include_full = self.full_vanilla_check.isChecked() and (
            "Vanilla" in names) and self.vanilla_events
        if include_full:
            known = set(e.get("name", "").lower() for c, e in rows if c == "Vanilla")
            for name in self.vanilla_events:
                if name.lower() not in known:
                    rows.append(("Vanilla", {"name": name, "mode": "event", "insert": name,
                                             "description": "", "source": "All Vanilla Animation Events list",
                                             "_listed_only": True}))
        query = self.search_edit.text().strip().lower()
        if query:
            rows = [(c, e) for c, e in rows
                    if query in e.get("name", "").lower() or query in e.get("description", "").lower()
                    or query in e.get("example", "").lower()]
        return rows

    def refresh_table(self):
        self._rows = self._visible_entries()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(self._rows))
        for row, (cat, entry) in enumerate(self._rows):
            name_item = QtWidgets.QTableWidgetItem(entry.get("name", ""))
            if entry.get("unverified"):
                name_item.setForeground(QtGui.QBrush(QtGui.QColor("#d8b45a")))
                name_item.setToolTip("Behaviour not confirmed by a documented source")
            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem(cat))
            summary = _summary(entry.get("description", "")) or "(listed in the vanilla event list, no description)"
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem(summary))
        if self._rows:
            self.table.selectRow(0)
            # selectRow(0) emits nothing when row 0 was already selected
            self.show_details()
        else:
            self.details.setHtml("<p><i>No annotations match.</i></p>")

    def selected_entry(self):
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        index = rows[0].row()
        if 0 <= index < len(self._rows):
            return self._rows[index][1]
        return None

    def show_details(self):
        entry = self.selected_entry()
        if entry is None:
            return
        html = "<h3 style='color: #FFA500;'>%s</h3>" % _html(entry.get("name", ""))
        if entry.get("description"):
            html += "<p>%s</p>" % _html(entry["description"])
        elif entry.get("_listed_only"):
            html += "<p><i>Listed in your vanilla event list. No description is available; most names in that list are behavior graph transitions rather than annotations.</i></p>"
        if entry.get("example"):
            html += "<p><b>Example:</b> <code>%s</code></p>" % _html(entry["example"])
        if entry.get("timeline"):
            html += ("<table cellspacing='0' cellpadding='3'>"
                     "<tr><th align='left'>Time</th><th align='left'>Annotation</th><th align='left'>Why</th></tr>")
            for row in entry["timeline"]:
                note = row[2] if len(row) > 2 else ""
                html += "<tr><td>%.3f</td><td><code>%s</code></td><td>%s</td></tr>" % (
                    float(row[0]), _html(row[1]), _html(note))
            html += "</table>"
        mode = entry.get("mode", "event")
        if mode == "info":
            html += "<p><i>Explanation only, not an annotation to insert.</i></p>"
        elif mode == "example":
            html += "<p><b>Copy</b> puts these lines on the clipboard in hkanno anno.txt format.</p>"
        elif mode == "param":
            html += "<p><b>Use:</b> appended to a Collision_ line with |</p>"
        elif mode == "payload":
            html += "<p><b>Use:</b> written as PIE.&lt;instruction&gt;, or after the dot of another annotation</p>"
        if entry.get("unverified"):
            html += "<p style='color: #d8b45a;'>Behaviour not confirmed by a documented source.</p>"
        if entry.get("source"):
            html += "<p style='color: #888;'>Source: %s</p>" % _html(entry["source"])
        self.details.setHtml(html)

    # ------------------------------------------------------------------ actions
    def copy_selected(self):
        entry = self.selected_entry()
        if entry is None:
            return
        if entry.get("timeline"):
            # hkanno anno.txt format: one "<seconds> <annotation>" per line
            text = "\n".join("%f %s" % (float(r[0]), r[1]) for r in entry["timeline"])
            QtWidgets.QApplication.clipboard().setText(text)
            notify("Copied %d annotation lines" % len(entry["timeline"]))
            return
        text = entry.get("example") or entry.get("insert") or entry.get("name", "")
        QtWidgets.QApplication.clipboard().setText(text)
        notify("Copied: %s" % text)

    def use_selected(self):
        entry = self.selected_entry()
        if entry is None or self.creator is None:
            return
        if entry.get("timeline"):
            notify("Example setups are reference only; use Copy to get the lines")
            return
        if entry.get("mode") == "info":
            notify("This entry is an explanation, not an annotation to insert")
            return
        field = self.creator.manual_text_edit
        field.setText(apply_reference_entry(field.text(), entry))
        field.setCursorPosition(len(field.text()))


class SkyrimAnnotationCreator(QtWidgets.QDialog):
    """Dialog for creating Skyrim animation annotations/bookmarks"""
    
    def __init__(self, parent=None):
        super(SkyrimAnnotationCreator, self).__init__(parent)
        self.setWindowTitle("Skyrim Animation Annotation Creator")
        self.setMinimumSize(550, 600)
        self.resize(660, 780)  # 20% larger than the original 550 x 650
        
        # Remove help button
        _set_closable_dialog_flags(self)
        
        # Load presets
        self.builtin_presets = ANNOTATION_PRESETS.copy()
        self.custom_presets = load_custom_presets()
        self.all_presets = {**self.builtin_presets, **self.custom_presets}
        
        self._last_range = None
        self.create_ui()
        self.refresh_preview()
        
        # The dialog is modal, but Maya's time slider still works; poll the range
        self._range_timer = QtCore.QTimer(self)
        self._range_timer.setInterval(400)
        self._range_timer.timeout.connect(self._poll_timeline_range)
        self._range_timer.start()
    
    def create_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(10)
        
        # Title
        title = QtWidgets.QLabel("<h2 style='color: #FFA500;'>Skyrim Animation Annotations</h2>")
        layout.addWidget(title)
        
        # Custom preset buttons
        preset_btn_layout = QtWidgets.QHBoxLayout()
        self.create_preset_btn = QtWidgets.QPushButton("Create Custom Preset")
        self.create_preset_btn.clicked.connect(self.create_custom_preset)
        self.edit_preset_btn = QtWidgets.QPushButton("Edit Custom Preset")
        self.edit_preset_btn.setToolTip("Edit the selected custom preset (built-in presets cannot be edited)")
        self.edit_preset_btn.clicked.connect(self.edit_custom_preset)
        self.edit_preset_btn.setEnabled(False)
        self.delete_preset_btn = QtWidgets.QPushButton("Delete Custom Preset")
        self.delete_preset_btn.clicked.connect(self.delete_custom_preset_action)
        self.delete_preset_btn.setEnabled(False)
        preset_btn_layout.addWidget(self.create_preset_btn)
        preset_btn_layout.addWidget(self.edit_preset_btn)
        preset_btn_layout.addWidget(self.delete_preset_btn)
        layout.addLayout(preset_btn_layout)
        
        # Preset selection
        preset_layout = QtWidgets.QHBoxLayout()
        preset_layout.addWidget(QtWidgets.QLabel("Preset:"))
        self.preset_combo = QtWidgets.QComboBox()
        self.update_preset_combo()
        self.preset_combo.currentIndexChanged.connect(self.on_preset_changed)
        preset_layout.addWidget(self.preset_combo, 1)
        layout.addLayout(preset_layout)
        
        # Mode selection
        mode_layout = QtWidgets.QHBoxLayout()
        mode_layout.addWidget(QtWidgets.QLabel("Mode:"))
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItem("Clear Existing Bookmarks")
        self.mode_combo.addItem("Add to Existing Bookmarks")
        mode_layout.addWidget(self.mode_combo, 1)
        layout.addLayout(mode_layout)
        
        # Frame positions
        frame_group = QtWidgets.QGroupBox("Frame Positions")
        frame_layout = QtWidgets.QGridLayout(frame_group)
        
        frame_layout.addWidget(QtWidgets.QLabel("Frame X:"), 0, 0)
        self.frame_x_spin = QtWidgets.QSpinBox()
        self.frame_x_spin.setRange(0, 9999)
        self.frame_x_spin.setValue(5)
        self.frame_x_spin.setToolTip("Primary annotation frame (e.g., first footstep), in 30 fps frames from the range start. Scaled to the scene frame rate.")
        frame_layout.addWidget(self.frame_x_spin, 0, 1)
        
        frame_layout.addWidget(QtWidgets.QLabel("Frame X2:"), 0, 2)
        self.frame_x2_spin = QtWidgets.QSpinBox()
        self.frame_x2_spin.setRange(0, 9999)
        self.frame_x2_spin.setValue(15)
        self.frame_x2_spin.setToolTip("Secondary annotation frame (e.g., second footstep), in 30 fps frames. Scaled to the scene frame rate.")
        frame_layout.addWidget(self.frame_x2_spin, 0, 3)
        
        frame_layout.addWidget(QtWidgets.QLabel("Frame X3:"), 1, 0)
        self.frame_x3_spin = QtWidgets.QSpinBox()
        self.frame_x3_spin.setRange(0, 9999)
        self.frame_x3_spin.setValue(25)
        self.frame_x3_spin.setToolTip("Tertiary annotation frame (optional), in 30 fps frames. Scaled to the scene frame rate.")
        frame_layout.addWidget(self.frame_x3_spin, 1, 1)
        
        # Frame X fields count from the start of the playback range; show where they land
        self.range_label = QtWidgets.QLabel("")
        self.range_label.setStyleSheet("color: #9ecbff;")
        frame_layout.addWidget(self.range_label, 2, 0, 1, 4)
        for spin in (self.frame_x_spin, self.frame_x2_spin, self.frame_x3_spin):
            spin.valueChanged.connect(self.refresh_preview)
        
        layout.addWidget(frame_group)
        
        # Preset info display
        info_group = QtWidgets.QGroupBox("Preset Information")
        info_layout = QtWidgets.QVBoxLayout(info_group)
        self.info_text = QtWidgets.QTextEdit()
        self.info_text.setReadOnly(True)
        self.info_text.setMinimumHeight(120)
        self.info_text.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        self.info_text.setStyleSheet("background-color: #2A2A2A; color: #E0E0E0;")
        info_layout.addWidget(self.info_text)
        # The info panel takes all extra height when the window is resized
        layout.addWidget(info_group, 1)
        
        # Manual annotation entry
        manual_group = QtWidgets.QGroupBox("Add Manual Annotation")
        manual_layout = QtWidgets.QHBoxLayout(manual_group)
        
        manual_layout.addWidget(QtWidgets.QLabel("Frame:"))
        self.manual_frame_spin = QtWidgets.QSpinBox()
        self.manual_frame_spin.setRange(0, 99999)
        manual_layout.addWidget(self.manual_frame_spin)
        
        manual_layout.addWidget(QtWidgets.QLabel("Text:"))
        self.manual_text_edit = QtWidgets.QLineEdit()
        self.manual_text_edit.setPlaceholderText("e.g., FootLeft, weaponSwing...")
        manual_layout.addWidget(self.manual_text_edit, 1)
        
        add_btn = QtWidgets.QPushButton("Add")
        add_btn.clicked.connect(self.add_manual_annotation)
        manual_layout.addWidget(add_btn)
        
        layout.addWidget(manual_group)
        
        # Buttons
        btn_layout = QtWidgets.QHBoxLayout()
        
        help_btn = QtWidgets.QPushButton("Help")
        help_btn.clicked.connect(self.show_help)
        btn_layout.addWidget(help_btn)
        
        reference_btn = QtWidgets.QPushButton("Annotation Reference...")
        reference_btn.setToolTip("Known annotations for Vanilla, MCO, Precision, Payload Interpreter, Move To Attacker and more")
        reference_btn.clicked.connect(self.show_reference)
        btn_layout.addWidget(reference_btn)
        
        btn_layout.addStretch()
        
        create_btn = QtWidgets.QPushButton("Create Annotations")
        create_btn.setDefault(True)
        create_btn.clicked.connect(self.create_annotations)
        btn_layout.addWidget(create_btn)
        
        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        btn_layout.addWidget(close_btn)
        
        layout.addLayout(btn_layout)
    
    def update_preset_combo(self):
        """Update the preset dropdown"""
        self.preset_combo.clear()
        
        # Separate built-in and custom presets
        builtin_names = sorted(self.builtin_presets.keys())
        custom_names = sorted(self.custom_presets.keys())
        
        # Add built-in presets
        for name in builtin_names:
            self.preset_combo.addItem(name, "builtin")
        
        # Add separator and custom presets
        if custom_names:
            self.preset_combo.insertSeparator(self.preset_combo.count())
            for name in custom_names:
                self.preset_combo.addItem(name + " (Custom)", "custom")
    
    def on_preset_changed(self):
        """Handle preset selection change"""
        self.update_preset_info()
        
        # Enable delete button only for custom presets
        preset_type = self.preset_combo.currentData()
        self.delete_preset_btn.setEnabled(preset_type == "custom")
        self.edit_preset_btn.setEnabled(preset_type == "custom")
    
    def _fps_scale(self):
        """Scene fps / 30: how many scene frames one 30 fps frame value covers."""
        return scene_fps() / BASELINE_FPS

    def _frame_args(self):
        """Frame X / X2 / X3 values and fps scale, in resolve_position order."""
        return (self.frame_x_spin.value(), self.frame_x2_spin.value(), self.frame_x3_spin.value(),
                self._fps_scale())

    def _timeline_range(self):
        """Current playback range (start, end), or None when Maya cannot be queried."""
        try:
            return (cmds.playbackOptions(query=True, minTime=True),
                    cmds.playbackOptions(query=True, maxTime=True))
        except Exception:
            return None

    def _poll_timeline_range(self):
        """Timer callback: refresh the preview when the playback range changes."""
        current = self._timeline_range()
        if current != self._last_range or scene_fps() != getattr(self, "_last_fps", None):
            self.refresh_preview()

    def refresh_preview(self):
        """Redraw the range line and the preset preview from the current timeline."""
        self._last_range = self._timeline_range()
        self._last_fps = scene_fps()
        if self._last_range is None:
            self.range_label.setText("Timeline range unavailable")
        else:
            start, end = self._last_range
            fx, fx2, fx3, scale = self._frame_args()
            rate = "%g fps" % self._last_fps
            if abs(scale - 1.0) > 1e-9:
                rate += ", values x%g" % scale
            self.range_label.setText(
                "Timeline %s to %s (%s)    Frame X = %s    X2 = %s    X3 = %s" % (
                    _fmt_frame(start), _fmt_frame(end), rate,
                    _fmt_frame(resolve_position("frameX", start, end, fx, fx2, fx3, scale)[0]),
                    _fmt_frame(resolve_position("frameX2", start, end, fx, fx2, fx3, scale)[0]),
                    _fmt_frame(resolve_position("frameX3", start, end, fx, fx2, fx3, scale)[0])))
        self.update_preset_info()

    def update_preset_info(self):
        """Update the preset information display, with the frame each row lands on."""
        preset_name = self.preset_combo.currentText().replace(" (Custom)", "")
        preset_data = self.all_presets.get(preset_name, {})

        html = "<h3 style='color: #FFA500;'>%s</h3>" % _html(preset_name)

        desc = preset_data.get("description", "")
        if desc:
            html += "<p>%s</p>" % _html(desc)

        rng = self._timeline_range()
        html += "<p><b>Annotations</b>"
        if rng:
            html += " (timeline %s to %s)" % (_fmt_frame(rng[0]), _fmt_frame(rng[1]))
        html += ":</p>"
        html += ("<table cellspacing='0' cellpadding='3'>"
                 "<tr><th align='left'>Frame</th><th align='left'>Position</th><th align='left'>Text</th></tr>")
        annos = list(preset_data.get("annotations", []))
        if rng:
            annos = sort_annotations_by_frame(annos, rng[0], rng[1], *self._frame_args())
        for anno in annos:
            pos = str(anno.get("position", "?"))
            text = str(anno.get("text", ""))
            html += "<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
                self._preview_frames(pos, rng), _html(pos), _html(text))
        html += "</table>"

        # Check if it's a custom preset
        if preset_name in self.custom_presets:
            html += "<p style='color: #90EE90;'><i>Custom Preset</i></p>"

        self.info_text.setHtml(html)

    def _preview_frames(self, position, rng):
        """HTML for the frame(s) a position resolves to; red when invalid or outside the range."""
        if rng is None:
            return "?"
        start, end = rng
        frames = resolve_position(position, start, end, *self._frame_args())
        if frames is None:
            return "<span style='color: #f44336;'><b>invalid</b></span>"
        if not frames:
            return "<span style='color: #f44336;'>none (range too short)</span>"
        if len(frames) == 1:
            label = _fmt_frame(frames[0])
        else:
            label = "%s to %s (%d)" % (_fmt_frame(frames[0]), _fmt_frame(frames[-1]), len(frames))
        outside = [f for f in frames if f < start or f > end]
        if outside:
            return "<span style='color: #f44336;'><b>%s</b> outside range</span>" % label
        return "<b>%s</b>" % label

    def calculate_frame(self, position):
        """Calculate the first frame for a position string (see resolve_position)."""
        frames = self.calculate_frames(position)
        if frames:
            return frames[0]
        return cmds.playbackOptions(query=True, minTime=True)

    def calculate_frames(self, position):
        """Expand a position string to a list of frames.

        Handles frame0 / frameN / frameX / frameX2 / frameX3 / frameLast with an
        optional +N or -N, and 'everyN[:M[:S]]' (one annotation every N frames
        from frame0+S up to frameLast-M, M defaults to 2; the FF7 stops use
        every3:6 + frameLast-5). An unknown string returns [] and is logged.
        """
        start_frame = cmds.playbackOptions(query=True, minTime=True)
        end_frame = cmds.playbackOptions(query=True, maxTime=True)
        frames = resolve_position(position, start_frame, end_frame, *self._frame_args())
        if frames is None:
            log_message("Unknown position '%s': annotation skipped" % position)
            return []
        return frames

    def create_annotations(self):
        """Create annotations based on selected preset"""
        preset_name = self.preset_combo.currentText().replace(" (Custom)", "")
        preset_data = self.all_presets.get(preset_name, {})

        if not preset_data:
            QtWidgets.QMessageBox.warning(self, "Error", "No preset data found")
            return

        # Check every position before touching the existing bookmarks
        bad = [str(anno.get("position", "")) for anno in preset_data.get("annotations", [])
               if anno.get("text", "") and not is_valid_position(anno.get("position", "frame0"))]
        if bad:
            QtWidgets.QMessageBox.warning(
                self, "Invalid Position",
                "Preset '%s' has positions that are not understood:\n\n    %s\n\n"
                "Nothing was created. Valid forms: %s." % (preset_name, "\n    ".join(bad), POSITION_FORMATS_HELP))
            return

        # Clear existing if requested
        if self.mode_combo.currentIndex() == 0:
            clear_maya_bookmarks()

        # Create annotations
        count = 0
        for anno in preset_data.get("annotations", []):
            text = anno.get("text", "")
            if not text:
                continue
            for frame in self.calculate_frames(anno.get("position", "frame0")):
                if create_maya_bookmark(frame, text):
                    count += 1

        notify("Created %d annotations from '%s'" % (count, preset_name))

    def add_manual_annotation(self):
        """Add a single manual annotation"""
        frame = self.manual_frame_spin.value()
        text = self.manual_text_edit.text().strip()
        
        if not text:
            QtWidgets.QMessageBox.warning(self, "Error", "Please enter annotation text")
            return
        
        if create_maya_bookmark(frame, text):
            cmds.inViewMessage(
                assistMessage="Added annotation '%s' at frame %d" % (text, frame),
                position='topCenter',
                fade=True,
                fadeOutTime=2000
            )
            self.manual_text_edit.clear()
    
    def create_custom_preset(self):
        """Create a new custom preset"""
        self._open_preset_editor(None)

    def edit_custom_preset(self):
        """Edit the selected custom preset"""
        preset_name = self.preset_combo.currentText().replace(" (Custom)", "")
        if preset_name not in self.custom_presets:
            return
        self._open_preset_editor(preset_name)

    def _select_preset(self, name):
        """Select a custom preset in the dropdown by name."""
        index = self.preset_combo.findText(name + " (Custom)")
        if index >= 0:
            self.preset_combo.setCurrentIndex(index)

    def _open_preset_editor(self, existing_name):
        editor = self._build_preset_editor(existing_name)
        # Modeless: a window-modal dialog would also block Maya, which is the
        # creator's parent. Save updates the preset list itself, so nothing
        # waits on this window.
        dialog = editor["dialog"]
        dialog.setModal(False)
        dialog.finished.connect(lambda _result: dialog.deleteLater())
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _build_preset_editor(self, existing_name=None):
        """
        Build the create / edit preset dialog.

        With existing_name the fields start filled from that custom preset and
        Save writes back to it (renaming the file when the name changes).
        Returns the dialog, its widgets and the save function, kept apart from
        exec_() so the dialog can be driven without a modal loop.
        """
        editing = existing_name is not None
        existing = self.custom_presets.get(existing_name, {}) if editing else {}
        existing_annos = list(existing.get("annotations", []))

        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Edit Custom Preset" if editing else "Create Custom Preset")
        dialog.setMinimumSize(500, 500)

        layout = QtWidgets.QVBoxLayout(dialog)

        # Name
        name_layout = QtWidgets.QHBoxLayout()
        name_layout.addWidget(QtWidgets.QLabel("Preset Name:"))
        name_edit = QtWidgets.QLineEdit()
        if editing:
            name_edit.setText(existing_name)
        name_layout.addWidget(name_edit)
        layout.addLayout(name_layout)

        # Description
        desc_layout = QtWidgets.QHBoxLayout()
        desc_layout.addWidget(QtWidgets.QLabel("Description:"))
        desc_edit = QtWidgets.QLineEdit()
        desc_edit.setText(existing.get("description", ""))
        desc_layout.addWidget(desc_edit)
        layout.addLayout(desc_layout)

        # Annotations table
        layout.addWidget(QtWidgets.QLabel("Annotations:"))
        table = QtWidgets.QTableWidget()
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels(["Position", "Text"])
        table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        table.setRowCount(max(6, len(existing_annos) + 2))
        for row, anno in enumerate(existing_annos):
            table.setItem(row, 0, QtWidgets.QTableWidgetItem(str(anno.get("position", ""))))
            table.setItem(row, 1, QtWidgets.QTableWidgetItem(str(anno.get("text", ""))))
        layout.addWidget(table)

        # Keep rows in frame order: on open, and whenever a position is committed
        sorting = [False]

        def frame_context():
            rng = self._timeline_range() or (0.0, 0.0)
            return (rng[0], rng[1]) + self._frame_args()

        def sort_rows(follow_row=None):
            """Rebuild the table in frame order; blank rows stay at the bottom."""
            if sorting[0]:
                return
            sorting[0] = True
            try:
                rows = []
                follow = None
                for row in range(table.rowCount()):
                    pos_item = table.item(row, 0)
                    text_item = table.item(row, 1)
                    pos = pos_item.text() if pos_item else ""
                    text = text_item.text() if text_item else ""
                    if not pos.strip() and not text.strip():
                        continue
                    entry = {"position": pos, "text": text, "_row": row}
                    if row == follow_row:
                        follow = entry
                    rows.append(entry)
                ordered = sort_annotations_by_frame(rows, *frame_context())
                total = table.rowCount()
                table.blockSignals(True)
                table.clearContents()
                for row, entry in enumerate(ordered):
                    table.setItem(row, 0, QtWidgets.QTableWidgetItem(entry["position"]))
                    table.setItem(row, 1, QtWidgets.QTableWidgetItem(entry["text"]))
                table.setRowCount(max(total, len(ordered) + 1))
                table.blockSignals(False)
                if follow is not None:
                    table.setCurrentCell(ordered.index(follow), 1)
            finally:
                sorting[0] = False

        def on_item_changed(item):
            if sorting[0] or item.column() != 0:
                return
            row = item.row()
            # after the edit is committed, not inside Qt's commit
            QtCore.QTimer.singleShot(0, lambda: sort_rows(follow_row=row))

        table.itemChanged.connect(on_item_changed)
        sort_rows()


        # Row buttons
        row_btn_layout = QtWidgets.QHBoxLayout()
        add_row_btn = QtWidgets.QPushButton("Add Row")
        add_row_btn.clicked.connect(lambda: table.setRowCount(table.rowCount() + 1))
        row_btn_layout.addWidget(add_row_btn)

        def remove_selected_rows():
            rows = sorted(set(index.row() for index in table.selectedIndexes()), reverse=True)
            for row in rows:
                table.removeRow(row)

        remove_row_btn = QtWidgets.QPushButton("Remove Selected Row(s)")
        remove_row_btn.clicked.connect(remove_selected_rows)
        row_btn_layout.addWidget(remove_row_btn)
        layout.addLayout(row_btn_layout)

        # Help text
        help_text = QtWidgets.QLabel(
            "<small>Position formats: %s<br>"
            "Common annotations: FootLeft, FootRight, weaponSwing, weaponSheathe, SoundPlay.xxx</small>"
            % POSITION_FORMATS_HELP
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)

        # Buttons
        btn_layout = QtWidgets.QHBoxLayout()
        save_btn = QtWidgets.QPushButton("Save")
        cancel_btn = QtWidgets.QPushButton("Cancel")
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

        cancel_btn.clicked.connect(dialog.reject)

        def do_save():
            name = name_edit.text().strip()
            if not name:
                QtWidgets.QMessageBox.warning(dialog, "Error", "Please enter a preset name")
                return False

            if any(ch in name for ch in '\\/:*?"<>|'):
                QtWidgets.QMessageBox.warning(
                    dialog, "Error", "The preset name is used as a file name and cannot contain \\ / : * ? \" < > |")
                return False

            if name in self.builtin_presets:
                QtWidgets.QMessageBox.warning(dialog, "Error", "Cannot overwrite built-in preset")
                return False

            annotations = []
            problems = []
            for row in range(table.rowCount()):
                pos_item = table.item(row, 0)
                text_item = table.item(row, 1)
                pos = pos_item.text().strip() if pos_item else ""
                text = text_item.text().strip() if text_item else ""
                if not pos and not text:
                    continue
                if not pos or not text:
                    problems.append("Row %d: needs both a position and a text" % (row + 1))
                    continue
                if not is_valid_position(pos):
                    problems.append("Row %d: '%s' is not a valid position" % (row + 1, pos))
                    continue
                annotations.append({"position": pos, "text": text})

            if problems:
                QtWidgets.QMessageBox.warning(
                    dialog, "Error",
                    "\n".join(problems) + "\n\nValid positions: %s." % POSITION_FORMATS_HELP)
                return False

            if not annotations:
                QtWidgets.QMessageBox.warning(dialog, "Error", "Please add at least one annotation")
                return False

            # Saving under the name of a different existing custom preset
            if name in self.custom_presets and name != existing_name:
                confirm = QtWidgets.QMessageBox.question(
                    dialog, "Overwrite Preset",
                    "A custom preset named '%s' already exists. Overwrite it?" % name,
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
                )
                if confirm != QtWidgets.QMessageBox.Yes:
                    return False

            annotations = sort_annotations_by_frame(annotations, *frame_context())

            # Keep any extra keys the preset file already had
            preset_data = dict(existing)
            preset_data["description"] = desc_edit.text().strip()
            preset_data["annotations"] = annotations

            # Save to file
            save_custom_preset(name, preset_data)

            # A rename leaves the old file behind unless it is removed
            if editing and name != existing_name:
                delete_custom_preset(existing_name)
                self.custom_presets.pop(existing_name, None)

            # Update presets
            self.custom_presets[name] = preset_data
            self.all_presets = {**self.builtin_presets, **self.custom_presets}
            self.update_preset_combo()
            self._select_preset(name)

            dialog.accept()
            notify(("Updated custom preset: %s" if editing else "Created custom preset: %s") % name)
            return True

        save_btn.clicked.connect(do_save)
        return {
            "dialog": dialog,
            "name_edit": name_edit,
            "desc_edit": desc_edit,
            "table": table,
            "remove_selected_rows": remove_selected_rows,
            "save": do_save,
        }

    def delete_custom_preset_action(self):
        """Delete the selected custom preset"""
        preset_name = self.preset_combo.currentText().replace(" (Custom)", "")
        
        if preset_name not in self.custom_presets:
            return
        
        confirm = QtWidgets.QMessageBox.question(
            self, "Confirm Delete",
            "Delete custom preset '%s'?" % preset_name,
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        )
        
        if confirm == QtWidgets.QMessageBox.Yes:
            delete_custom_preset(preset_name)
            del self.custom_presets[preset_name]
            self.all_presets = {**self.builtin_presets, **self.custom_presets}
            self.update_preset_combo()
    
    def show_reference(self):
        """Open the annotation reference window (one per creator)."""
        ref = getattr(self, "_reference_dialog", None)
        try:
            if ref is not None and ref.isVisible():
                ref.showNormal()
                ref.raise_()
                ref.activateWindow()
                return ref
        except RuntimeError:
            pass
        ref = AnnotationReferenceDialog(creator=self, parent=self)
        ref.setModal(False)
        ref.finished.connect(lambda _result: ref.deleteLater())
        self._reference_dialog = ref
        ref.show()
        return ref

    def show_help(self):
        """Show help dialog"""
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle("Skyrim Annotation Help")
        _set_closable_dialog_flags(dialog)
        dialog.setMinimumSize(500, 400)
        
        layout = QtWidgets.QVBoxLayout(dialog)
        
        text = QtWidgets.QTextBrowser()
        text.setOpenExternalLinks(True)
        text.setHtml("""
        <h2 style='color: #FFA500;'>Skyrim Animation Annotations</h2>
        
        <h3>What are Annotations?</h3>
        <p>Annotations are markers embedded in HKX animation files that tell Skyrim's 
        engine when to trigger specific events during animation playback, such as:</p>
        <ul>
            <li>Footstep sounds (FootLeft, FootRight)</li>
            <li>Weapon swoosh sounds (weaponSwing)</li>
            <li>Weapon draw/sheathe events</li>
            <li>Custom sound playback</li>
            <li>MCO/DAR combat events</li>
        </ul>
        
        <h3>How to Use</h3>
        <ol>
            <li>Select a preset that matches your animation type</li>
            <li>Adjust Frame X/X2/X3 positions to match key moments in your animation</li>
            <li>Click "Create Annotations" to add bookmarks to Maya's timeline</li>
            <li>When you export, annotations will be embedded into the HKX file</li>
        </ol>
        
        <h3>Frame Position Reference</h3>
        <ul>
            <li><b>frame0:</b> First frame of animation</li>
            <li><b>frameX:</b> Primary event frame (use for first footstep, swing start, etc.)</li>
            <li><b>frameX2:</b> Secondary event frame (second footstep, hit frame, etc.)</li>
            <li><b>frameX3:</b> Tertiary event frame (recovery, end of combo, etc.)</li>
            <li><b>frameLast:</b> Last frame of animation</li>
            <li><b>frameN:</b> N frames after the first frame (frame0, frame1, frame12)</li>
            <li><b>+N / -N:</b> Any of the above takes an offset: frameX+2, frameX-1, frameX2+3, frameX2-3, frameX3+15, frameX3-2, frameLast-5</li>
            <li><b>Frame rate:</b> every frame number (Frame X fields, offsets, frameN, everyN) is a 30 fps frame. In a 60 fps scene each one covers two scene frames, so presets keep their timing in seconds. The Manual Annotation frame is a plain timeline frame and is not scaled.</li>
            <li><b>everyN / everyN:M / everyN:M:S:</b> One annotation every N frames up to frameLast-2 (or frameLast-M), starting at the first frame (or frame0+S). every3 = every 0.1 s at 30 fps</li>
        </ul>
        
        <h3>Common Annotation Types</h3>
        <ul>
            <li><b>FootLeft, FootRight:</b> Normal footstep sounds</li>
            <li><b>FootScuffLeft, FootScuffRight:</b> Sneaking footstep sounds</li>
            <li><b>weaponSwing:</b> Melee weapon swing sound. It plays only once per animation. For a second swing sound in the same clip, use <b>weaponLeftSwing</b> for the second one.</li>
            <li><b>weaponDraw, weaponSheathe:</b> Draw/sheathe events</li>
            <li><b>SoundPlay.xxx:</b> Play custom sound (replace xxx with sound path)</li>
        </ul>
        """)
        layout.addWidget(text)
        
        close_btn = QtWidgets.QPushButton("Close")
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)
        
        # Modeless, so it can stay open next to the creator and Maya
        dialog.setModal(False)
        dialog.finished.connect(lambda _result: dialog.deleteLater())
        dialog.show()


def _find_open_window(object_name):
    """
    Return a visible top-level window with this objectName, or None.

    The exporter re-imports this module from file each time a button is
    pressed, so a module-level variable cannot remember the open window.
    """
    app = QtWidgets.QApplication.instance()
    if app is None:
        return None
    for widget in app.topLevelWidgets():
        try:
            if widget.objectName() == object_name and widget.isVisible():
                return widget
        except RuntimeError:
            # wrapper whose C++ object is already gone
            continue
    return None


CREATOR_DIALOG_NAME = "SkyrimAnnotationCreatorDialog"


def show_annotation_creator(parent=None):
    """
    Show the annotation creator without blocking Maya.

    The window is modeless, so the timeline, viewport and outliner stay
    usable while it is open. If it is already open it is brought to the
    front instead of opening a second copy.
    """
    existing = _find_open_window(CREATOR_DIALOG_NAME)
    if existing is not None:
        existing.showNormal()
        existing.raise_()
        existing.activateWindow()
        return existing

    dialog = SkyrimAnnotationCreator(parent)
    dialog.setObjectName(CREATOR_DIALOG_NAME)
    dialog.setModal(False)
    # Close button and window X both end in finished(); free the window then
    dialog.finished.connect(lambda _result: dialog.deleteLater())
    dialog.show()
    dialog.raise_()
    dialog.activateWindow()
    return dialog


# For standalone testing
if __name__ == "__main__":
    show_annotation_creator()

