"""
Export Process: Skyrim - HKX Animation Conversion
Compatible with Maya 2025 (Python 3, PySide6) and Maya 2022- (Python 2, PySide2)

This module provides post-export FBX to HKX conversion for Skyrim animations.
It registers itself with the HaxExporterSettings system.

Features:
- FBX to HKX conversion via blender-hkx
- Timeline bookmark/annotation integration for Skyrim animations
- Automatic annotation embedding via hkanno64
"""

from __future__ import print_function
import sys
import os
import json
import subprocess
import math
import re
import bisect
import struct
import xml.etree.ElementTree as ET
from xml.dom import minidom

# Maya imports
import maya.cmds as cmds

# PySide compatibility for Maya versions
try:
    from PySide6 import QtCore, QtGui, QtWidgets
    PYSIDE_VERSION = 6
except ImportError:
    try:
        from PySide2 import QtCore, QtGui, QtWidgets
        PYSIDE_VERSION = 2
    except ImportError:
        PYSIDE_VERSION = None

# Import the settings system
try:
    import HaxExporterSettings
except ImportError:
    try:
        from . import HaxExporterSettings
    except ImportError:
        HaxExporterSettings = None
        print("[ExportProcess_Skyrim] Warning: Could not import HaxExporterSettings")

# Import annotation creator module
try:
    from . import SkyrimAnnotationCreator
except ImportError:
    try:
        import SkyrimAnnotationCreator
    except ImportError:
        SkyrimAnnotationCreator = None
        print("[ExportProcess_Skyrim] Warning: Could not import SkyrimAnnotationCreator")

# Process ID and display name
PROCESS_ID = "skyrim"
PROCESS_NAME = "Skyrim (FBX → HKX)"

# Settings storage
SETTINGS_ATTR = "skyrimProcessSettings"

# Available skeleton files - (Display Name, Filename)
SKELETON_OPTIONS = [
    ("Male (Default)", "Skeleton.hkx"),
    ("1st Person", "1skeleton.hkx"),
    ("Female", "femskeleton.hkx"),
    ("XP32", "xpskeleton.hkx"),
    ("XPMS", "skeleton242.hkx"),
    ("Giant", "GiantSkeleton.hkx"),
    ("Draugr", "Draugrskeleton.hkx"),
    ("Falmer", "Falmerskeleton.hkx"),
]

# Target game formats
TARGET_OPTIONS = [
    ("Skyrim SE / AE (64-bit)", "AMD64"),
    ("Skyrim LE (32-bit)", "WIN32")
]

DEFAULT_SETTINGS = {
    "hkxToolPath": "",
    "skeleton": "Skeleton.hkx",
    "targetGame": "AMD64",
    "keepXml": False,
    "hkannoPath": "",
    "embedAnnotations": True,
    "uncompressed": False,      # every clip uncompressed; one clip: tick "Unc" on its row in the exporter
    "hkxconvPath": "",          # hkxconv.exe, needed for uncompressed output; found by itself when empty
}


def log_message(message):
    """Log a message"""
    print("[Skyrim Export] " + str(message))


def log_verbose(message):
    """Log a verbose message (only if verbose logging is enabled)"""
    try:
        if HaxExporterSettings and HaxExporterSettings.get_verbose_logging():
            print("[Skyrim Export] [VERBOSE] " + str(message))
    except:
        pass


def is_verbose():
    """Check if verbose logging is enabled"""
    try:
        return HaxExporterSettings and HaxExporterSettings.get_verbose_logging()
    except:
        return False


def load_settings():
    """Load Skyrim-specific settings from scene"""
    try:
        node = HaxExporterSettings.get_settings_node()
        if cmds.attributeQuery(SETTINGS_ATTR, node=node, exists=True):
            settings_json = cmds.getAttr(node + "." + SETTINGS_ATTR)
            if settings_json:
                settings = json.loads(settings_json)
                merged = DEFAULT_SETTINGS.copy()
                merged.update(settings)
                return autofill_hkanno_path(merged)
    except Exception as e:
        log_message("Error loading settings: %s" % str(e))
    return DEFAULT_SETTINGS.copy()


def save_settings(settings):
    """Save Skyrim-specific settings to scene"""
    try:
        node = HaxExporterSettings.get_settings_node()
        if not cmds.attributeQuery(SETTINGS_ATTR, node=node, exists=True):
            cmds.addAttr(node, longName=SETTINGS_ATTR, dataType="string")
        cmds.setAttr(node + "." + SETTINGS_ATTR, json.dumps(settings), type="string")
    except Exception as e:
        log_message("Error saving settings: %s" % str(e))


def validate_tool_path(path):
    """Validate the HKX Conversion Tool path"""
    if not path or not os.path.isdir(path):
        return False, "Path does not exist"
    
    blender_hkx = os.path.join(path, "blender-hkx.exe")
    if not os.path.exists(blender_hkx):
        return False, "blender-hkx.exe not found"
    
    return True, "Valid"


def has_hkanno(path):
    """True when the folder contains hkanno64.exe."""
    return bool(path) and os.path.isfile(os.path.join(path, "hkanno64.exe"))


def find_hkanno_path(tool_path, max_depth=3):
    """
    Look for the folder holding hkanno64.exe inside the HKX Conversion Tool
    folder. Checks the folder itself, then the usual subfolder names, then
    walks down a few levels. Returns "" when nothing is found.
    """
    if not tool_path or not os.path.isdir(tool_path):
        return ""
    candidates = [tool_path]
    for name in ("HKANNO64", "HKAnno64", "hkanno64", "HKAnno", "hkanno"):
        candidates.append(os.path.join(tool_path, name))
    for candidate in candidates:
        if has_hkanno(candidate):
            return candidate.replace("\\", "/")
    try:
        for root, dirs, files in os.walk(tool_path):
            rel = os.path.relpath(root, tool_path)
            depth = 0 if rel == "." else len(rel.split(os.sep))
            if depth >= max_depth:
                dirs[:] = []
            if any(f.lower() == "hkanno64.exe" for f in files):
                return root.replace("\\", "/")
    except Exception:
        pass
    return ""


def autofill_hkanno_path(settings):
    """
    Fill settings["hkannoPath"] from the tool folder when the tool path is
    valid and the current hkanno path is empty or no longer holds
    hkanno64.exe. A working path the user chose is never replaced.
    """
    tool_path = settings.get("hkxToolPath", "")
    if not validate_tool_path(tool_path)[0]:
        return settings
    if has_hkanno(settings.get("hkannoPath", "")):
        return settings
    found = find_hkanno_path(tool_path)
    if found:
        settings["hkannoPath"] = found
        log_message("Auto-detected hkanno64 folder: %s" % found)
    return settings


# ============================================================================
# SETTINGS WIDGET
# ============================================================================

class SkyrimSettingsWidget(QtWidgets.QWidget):
    """Widget containing Skyrim-specific settings"""
    
    def __init__(self, parent=None):
        super(SkyrimSettingsWidget, self).__init__(parent)
        self.settings = load_settings()
        self.create_ui()
        self.load_current_settings()
    
    def create_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        layout.setSpacing(8)
        
        # Path section
        path_label = QtWidgets.QLabel("HKX Conversion Tool Path:")
        layout.addWidget(path_label)
        
        path_row = QtWidgets.QHBoxLayout()
        self.path_field = QtWidgets.QLineEdit()
        self.path_field.setPlaceholderText("Path to folder containing blender-hkx.exe...")
        self.path_field.textChanged.connect(self.on_path_changed)
        path_row.addWidget(self.path_field)
        
        browse_btn = QtWidgets.QPushButton("Browse...")
        browse_btn.setMaximumWidth(80)
        browse_btn.clicked.connect(self.browse_path)
        path_row.addWidget(browse_btn)
        layout.addLayout(path_row)
        
        self.status_label = QtWidgets.QLabel("")
        layout.addWidget(self.status_label)
        
        # HKAnno64 path (optional)
        hkanno_label = QtWidgets.QLabel("HKAnno64 Path (for annotations):")
        layout.addWidget(hkanno_label)
        
        hkanno_row = QtWidgets.QHBoxLayout()
        self.hkanno_field = QtWidgets.QLineEdit()
        self.hkanno_field.setPlaceholderText("Path to folder containing hkanno64.exe (optional)...")
        self.hkanno_field.textChanged.connect(self.on_hkanno_changed)
        hkanno_row.addWidget(self.hkanno_field)
        
        hkanno_browse_btn = QtWidgets.QPushButton("Browse...")
        hkanno_browse_btn.setMaximumWidth(80)
        hkanno_browse_btn.clicked.connect(self.browse_hkanno_path)
        hkanno_row.addWidget(hkanno_browse_btn)
        layout.addLayout(hkanno_row)
        
        self.hkanno_status_label = QtWidgets.QLabel("")
        layout.addWidget(self.hkanno_status_label)
        
        # Options row - Skeleton and Target
        options_layout = QtWidgets.QHBoxLayout()
        
        options_layout.addWidget(QtWidgets.QLabel("Skeleton:"))
        self.skeleton_combo = QtWidgets.QComboBox()
        for display_name, filename in SKELETON_OPTIONS:
            self.skeleton_combo.addItem(display_name, filename)
        options_layout.addWidget(self.skeleton_combo)
        
        options_layout.addSpacing(20)
        
        options_layout.addWidget(QtWidgets.QLabel("Target:"))
        self.target_combo = QtWidgets.QComboBox()
        for display, value in TARGET_OPTIONS:
            self.target_combo.addItem(display, value)
        options_layout.addWidget(self.target_combo)
        
        options_layout.addStretch()
        layout.addLayout(options_layout)
        
        # Checkboxes
        checkbox_layout = QtWidgets.QHBoxLayout()
        
        self.keep_xml_checkbox = QtWidgets.QCheckBox("Keep XML")
        self.keep_xml_checkbox.setToolTip("Keep the intermediate XML file for debugging")
        checkbox_layout.addWidget(self.keep_xml_checkbox)
        
        self.embed_annotations_checkbox = QtWidgets.QCheckBox("Embed Timeline Annotations")
        self.embed_annotations_checkbox.setToolTip(
            "Automatically embed Maya timeline bookmarks as HKX annotations on export.\n"
            "Requires hkanno64.exe path to be set."
        )
        checkbox_layout.addWidget(self.embed_annotations_checkbox)

        self.uncompressed_checkbox = QtWidgets.QCheckBox("Uncompressed (all clips)")
        self.uncompressed_checkbox.setToolTip(
            "Write every clip as an uncompressed (interleaved) animation: exact camera and bone values, about 13 times the file size.\n"
            "For one clip only, leave this off and tick 'Unc' on that clip's row in the exporter.\n"
            "Use it for clips with an animated camera: the packer stores translations at 8 bits, which makes a moving camera jitter.\n"
            "Needs hkxconv.exe (setting hkxconvPath, or hkxconv.exe in the HKX tool folder). 30 fps clips only."
        )
        checkbox_layout.addWidget(self.uncompressed_checkbox)
        
        checkbox_layout.addStretch()
        layout.addLayout(checkbox_layout)
        
        # Separator
        sep = QtWidgets.QFrame()
        sep.setFrameShape(QtWidgets.QFrame.HLine)
        sep.setFrameShadow(QtWidgets.QFrame.Sunken)
        layout.addWidget(sep)
        
        # Annotation Creator button
        anno_btn = QtWidgets.QPushButton("🎵 Open Annotation Creator...")
        anno_btn.setToolTip("Open the Skyrim Animation Annotation Creator to add timeline bookmarks")
        anno_btn.clicked.connect(self.open_annotation_creator)
        anno_btn.setStyleSheet("font-weight: bold; padding: 8px;")
        
        # Disable button if annotation module not available
        if SkyrimAnnotationCreator is None:
            anno_btn.setEnabled(False)
            anno_btn.setToolTip("Annotation Creator not available - module failed to load")
        
        layout.addWidget(anno_btn)
        
        # Info text
        info_label = QtWidgets.QLabel(
            "<b>Note:</b> FBX files must be exported as ASCII format. "
            "Use the Annotation Creator to add footstep sounds and other events."
        )
        info_label.setStyleSheet("color: #888; font-size: 9pt;")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)
    
    def load_current_settings(self):
        self.settings = load_settings()
        self.path_field.setText(self.settings.get("hkxToolPath", ""))
        self.hkanno_field.setText(self.settings.get("hkannoPath", ""))
        
        skel = self.settings.get("skeleton", "Skeleton.hkx")
        for i in range(self.skeleton_combo.count()):
            if self.skeleton_combo.itemData(i) == skel:
                self.skeleton_combo.setCurrentIndex(i)
                break
        
        target = self.settings.get("targetGame", "AMD64")
        for i in range(self.target_combo.count()):
            if self.target_combo.itemData(i) == target:
                self.target_combo.setCurrentIndex(i)
                break
        
        self.keep_xml_checkbox.setChecked(self.settings.get("keepXml", False))
        self.embed_annotations_checkbox.setChecked(self.settings.get("embedAnnotations", True))
        self.uncompressed_checkbox.setChecked(self.settings.get("uncompressed", False))
        
        self.validate_path()
        self.validate_hkanno_path()
    
    def browse_path(self):
        current = self.path_field.text()
        if not current or not os.path.isdir(current):
            current = ""
        
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select HKX Conversion Tool Folder", current,
            QtWidgets.QFileDialog.ShowDirsOnly
        )
        if path:
            self.path_field.setText(path)
    
    def browse_hkanno_path(self):
        current = self.hkanno_field.text()
        if not current or not os.path.isdir(current):
            current = ""
        
        path = QtWidgets.QFileDialog.getExistingDirectory(
            self, "Select HKAnno64 Folder", current,
            QtWidgets.QFileDialog.ShowDirsOnly
        )
        if path:
            self.hkanno_field.setText(path)
    
    def on_path_changed(self):
        valid = self.validate_path()
        # A valid tool folder with an empty hkanno field: look inside it
        if valid and not self.hkanno_field.text().strip():
            found = find_hkanno_path(self.path_field.text())
            if found:
                self.hkanno_field.setText(found)
    
    def on_hkanno_changed(self):
        self.validate_hkanno_path()
    
    def validate_path(self):
        path = self.path_field.text()
        if not path:
            self.status_label.setText("")
            self.status_label.setStyleSheet("")
            return False
        
        valid, msg = validate_tool_path(path)
        if valid:
            self.status_label.setText("✓ " + msg)
            self.status_label.setStyleSheet("color: #4CAF50; font-weight: bold;")
        else:
            self.status_label.setText("✗ " + msg)
            self.status_label.setStyleSheet("color: #f44336; font-weight: bold;")
        return valid
    
    def validate_hkanno_path(self):
        path = self.hkanno_field.text()
        if not path:
            self.hkanno_status_label.setText("(Optional - needed for annotation embedding)")
            self.hkanno_status_label.setStyleSheet("color: #888;")
            return False
        
        if not os.path.isdir(path):
            self.hkanno_status_label.setText("✗ Path does not exist")
            self.hkanno_status_label.setStyleSheet("color: #f44336; font-weight: bold;")
            return False
        
        hkanno_exe = os.path.join(path, "hkanno64.exe")
        if not os.path.exists(hkanno_exe):
            self.hkanno_status_label.setText("✗ hkanno64.exe not found")
            self.hkanno_status_label.setStyleSheet("color: #f44336; font-weight: bold;")
            return False
        
        self.hkanno_status_label.setText("✓ hkanno64.exe found")
        self.hkanno_status_label.setStyleSheet("color: #4CAF50; font-weight: bold;")
        return True
    
    def validate(self):
        """Validate settings before saving. Returns True if valid."""
        if not self.validate_path():
            QtWidgets.QMessageBox.warning(
                self, "Invalid Path",
                "Please provide a valid HKX Conversion Tool path."
            )
            return False
        return True
    
    def open_annotation_creator(self):
        """Open the annotation creator dialog"""
        if SkyrimAnnotationCreator is None:
            QtWidgets.QMessageBox.warning(
                self, "Not Available",
                "Annotation Creator module could not be loaded."
            )
            return
        
        try:
            parent = HaxExporterSettings.maya_main_window() if HaxExporterSettings else None
        except:
            parent = None
        
        SkyrimAnnotationCreator.show_annotation_creator(parent)
    
    def save_settings(self):
        """Save current settings"""
        self.settings["hkxToolPath"] = self.path_field.text()
        self.settings["hkannoPath"] = self.hkanno_field.text()
        self.settings["skeleton"] = self.skeleton_combo.currentData()
        self.settings["targetGame"] = self.target_combo.currentData()
        self.settings["keepXml"] = self.keep_xml_checkbox.isChecked()
        self.settings["embedAnnotations"] = self.embed_annotations_checkbox.isChecked()
        self.settings["uncompressed"] = self.uncompressed_checkbox.isChecked()
        save_settings(self.settings)


# ---------------------------------------------------------------------------
# Uncompressed HKX output (2026-11-19)
#
# blender-hkx only writes hkaSplineCompressedAnimation, with translations packed at 8 bits per axis over the range the
# track covers in a block. A track that travels far (an animated Camera3rd [Cam3] crossing a room) then moves in steps
# of up to a unit, which shows as camera jitter in game. This rewrites a packed clip as
# hkaInterleavedUncompressedAnimation: every frame of every track at float precision, taken from the same XML the
# packer was given. Annotations, duration and binding are kept as packed. The file is about 13 times larger.
#
# The XML holds object-space transforms; the clip wants each bone relative to its parent in the skeleton HKX, and
# track i is bone i of that skeleton (the packed binding has no track-to-bone table). Both come from the skeleton file.
# Needs hkxconv.exe (HKX <-> XML); plain Python otherwise.
# ---------------------------------------------------------------------------
import math as _unc_math
import os as _unc_os
import re as _unc_re
import shutil as _unc_shutil
import subprocess as _unc_subprocess
import tempfile as _unc_tempfile
import xml.etree.ElementTree as _unc_ET

UNCOMPRESSED_SIDECAR_SUFFIX = ".uncompressed.json"
HKXCONV_FALLBACKS = [
    r"E:\Downloads\Misc\hkxconv (with .net runtime included)-81744-v0-2-0-alpha-1673888132\hkxconv.exe",
]
_UNC_SKELETON_CACHE = {}


def find_hkxconv(settings, tool_path):
    """hkxconv.exe from the setting, the HKX tool folder, or a known download folder. '' if none exists."""
    candidates = [settings.get("hkxconvPath", "") or ""]
    if tool_path:
        candidates += [_unc_os.path.join(tool_path, "hkxconv.exe"), _unc_os.path.join(tool_path, "hkxconv", "hkxconv.exe")]
    candidates += HKXCONV_FALLBACKS
    for c in candidates:
        if c and _unc_os.path.isdir(c):
            c = _unc_os.path.join(c, "hkxconv.exe")
        if c and _unc_os.path.isfile(c):
            return c
    return ""


def uncompressed_requested(fbx_path, settings):
    """True when the clip's row is ticked (the exporter leaves <clip>.uncompressed.json next to the FBX) or the
    process setting 'uncompressed' is on for every clip."""
    if settings.get("uncompressed", False):
        return True
    return _unc_os.path.exists(_unc_os.path.splitext(fbx_path)[0] + UNCOMPRESSED_SIDECAR_SUFFIX)


def _unc_run(cmd):
    startupinfo = None
    if _unc_os.name == 'nt':
        startupinfo = _unc_subprocess.STARTUPINFO()
        startupinfo.dwFlags |= _unc_subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = 0
    r = _unc_subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo, timeout=300)
    if r.returncode:
        raise RuntimeError("%s failed: %s %s" % (_unc_os.path.basename(cmd[0]), (r.stdout or "")[-400:], (r.stderr or "")[-400:]))


def _q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def _q_conj(q):
    return (-q[0], -q[1], -q[2], q[3])


def _q_rot(q, v):
    r = _q_mul(_q_mul(q, (v[0], v[1], v[2], 0.0)), _q_conj(q))
    return (r[0], r[1], r[2])


def _q_norm(q):
    n = _unc_math.sqrt(sum(c * c for c in q)) or 1.0
    return tuple(c / n for c in q)


def _unc_skeleton(hkxconv, skeleton_path, work):
    """(bone names, parent indices, reference pose as (t, q xyzw, s) per bone) of the skeleton HKX.

    Read straight from the binary packfile, because the skeletons that ship with the HKX tool are 32-bit files and
    hkxconv only opens 64-bit ones. hk_2010.2 layout: hkaSkeleton = hkReferencedObject, name, parentIndices
    (hkArray of int16), bones (hkArray of hkaBone: name pointer + lock flag), referencePose (hkArray of hkQsTransform,
    three 16-byte vectors). Pointers are resolved through the data section's local fixup table. A file with two
    skeletons (animation and ragdoll) gives the one with more bones."""
    key = (_unc_os.path.abspath(skeleton_path), _unc_os.path.getmtime(skeleton_path))
    if key in _UNC_SKELETON_CACHE:
        return _UNC_SKELETON_CACHE[key]
    import struct as _st
    with open(skeleton_path, 'rb') as f:
        buf = f.read()
    if _st.unpack_from('<II', buf, 0) != (0x57E0E057, 0x10C0C010):
        raise RuntimeError("the skeleton is not a Havok binary packfile")
    ptr, little = buf[0x10], buf[0x11]
    if ptr not in (4, 8) or little != 1:
        raise RuntimeError("unsupported skeleton packfile (pointer size %d, little endian %d)" % (ptr, little))
    secs = []
    for i in range(_st.unpack_from('<i', buf, 0x14)[0]):
        off = 0x40 + i * 0x30
        tag = bytes(buf[off:off + 19]).split(b'\0')[0].decode('ascii', 'replace')
        start, local, glob, virt, _e, _i, end = _st.unpack_from('<7I', buf, off + 20)
        secs.append(dict(tag=tag, start=start, local=local, glob=glob, virt=virt, end=end))
    data = next(s for s in secs if s['tag'] == '__data__')
    base = data['start']
    ptrs = {}
    p, stop = base + data['local'], base + data['glob']
    while p + 8 <= stop:
        src, dst = _st.unpack_from('<ii', buf, p)
        p += 8
        if src != -1:
            ptrs[src] = dst
    head = 8 if ptr == 4 else 16                 # hkReferencedObject
    arr = 12 if ptr == 4 else 16                 # hkArray: pointer, size, capacity and flags
    bone_size = 8 if ptr == 4 else 16

    def cstr(off):
        a = base + off
        return bytes(buf[a:buf.index(b'\0', a)]).decode('ascii', 'replace')

    best = None
    p, stop = base + data['virt'], base + data['end']
    while p + 12 <= stop:
        src, sec, name_off = _st.unpack_from('<iii', buf, p)
        p += 12
        if src == -1:
            continue
        n0 = secs[sec]['start'] + name_off
        if bytes(buf[n0:buf.index(b'\0', n0)]) != b'hkaSkeleton':
            continue
        f_parents, f_bones, f_pose = src + head + ptr, src + head + ptr + arr, src + head + ptr + 2 * arr
        n_par = _st.unpack_from('<i', buf, base + f_parents + ptr)[0]
        n_bones = _st.unpack_from('<i', buf, base + f_bones + ptr)[0]
        n_pose = _st.unpack_from('<i', buf, base + f_pose + ptr)[0]
        if not (n_par == n_bones == n_pose) or n_bones <= 0 or f_parents not in ptrs or f_bones not in ptrs or f_pose not in ptrs:
            continue
        parents = list(_st.unpack_from('<%dh' % n_par, buf, base + ptrs[f_parents]))
        names = []
        for b in range(n_bones):
            at = ptrs[f_bones] + b * bone_size
            names.append(cstr(ptrs[at]) if at in ptrs else "")
        pose = []
        for b in range(n_pose):
            v = _st.unpack_from('<12f', buf, base + ptrs[f_pose] + b * 48)
            pose.append((v[0:3], v[4:8], v[8:11]))
        if best is None or n_bones > len(best[0]):
            best = (names, parents, pose)
    if best is None:
        raise RuntimeError("no hkaSkeleton found in %s" % _unc_os.path.basename(skeleton_path))
    _UNC_SKELETON_CACHE[key] = best
    return best


def _unc_xml_tracks(xml_content):
    """{track name: [(t, q xyzw, s) per frame]} in object space, and the frame count, from the blender-hkx XML."""
    root = _unc_ET.fromstring(xml_content)
    frames = int(root.find("int[@name='frames']").text)
    tracks = {}
    for tr in root.iter('track'):
        rows = []
        for el in tr.findall('transform'):
            v = [float(x) for x in el.text.split()]
            rows.append(((v[0], v[1], v[2]), (v[4], v[5], v[6], v[3]), (v[7], v[8], v[9])))   # the XML has w first
        tracks[tr.get('name')] = rows
    return tracks, frames


def write_uncompressed_hkx(hkx_path, xml_content, skeleton_path, hkxconv, log=None):
    """Rewrite the packed clip at hkx_path as an uncompressed (interleaved) animation. Returns a short description.
    Raises on any problem and leaves hkx_path untouched in that case; the result is checked before it replaces it."""
    work = _unc_tempfile.mkdtemp(prefix="hkxunc_")           # hkxconv dislikes long paths
    try:
        names, parents, pose = _unc_skeleton(hkxconv, skeleton_path, work)
        tracks, frames = _unc_xml_tracks(xml_content)
        packed = _unc_os.path.join(work, "in.hkx")
        xml_in = _unc_os.path.join(work, "in.xml")
        xml_out = _unc_os.path.join(work, "out.xml")
        out_hkx = _unc_os.path.join(work, "out.hkx")
        check_xml = _unc_os.path.join(work, "check.xml")
        _unc_shutil.copyfile(hkx_path, packed)
        _unc_run([hkxconv, "convert", "-v", "xml", packed, xml_in])
        with open(xml_in, "r", encoding="ascii", errors="replace") as f:
            text = f.read()
        if 'class="hkaSplineCompressedAnimation"' not in text:
            raise RuntimeError("the packed clip is not a spline-compressed animation")
        start = text.index('class="hkaSplineCompressedAnimation"')
        n_tracks = int(_unc_re.search(r'<hkparam name="numberOfTransformTracks">(\d+)</hkparam>', text[start:]).group(1))
        binding = _unc_re.search(r'<hkparam name="transformTrackToBoneIndices" numelements="(\d+)">([^<]*)</hkparam>', text)
        if binding and int(binding.group(1)):
            bone_of_track = [int(v) for v in binding.group(2).split()]
        else:
            bone_of_track = list(range(n_tracks))            # no table: track i is skeleton bone i
        if len(bone_of_track) != n_tracks or max(bone_of_track) >= len(names):
            raise RuntimeError("clip has %d tracks, the skeleton %d bones" % (n_tracks, len(names)))
        frames_packed = _unc_re.search(r'<hkparam name="numFrames">(\d+)</hkparam>', text[start:])
        if frames_packed and int(frames_packed.group(1)) != frames:
            raise RuntimeError("packed clip has %s frames, the XML %d" % (frames_packed.group(1), frames))

        # object-space transform of every skeleton bone per frame: from the XML, or the reference pose under its parent
        obj_cache = {}

        def obj(bone, f):
            got = obj_cache.get((bone, f))
            if got is not None:
                return got
            rows = tracks.get(names[bone])
            if rows is not None:
                got = rows[f]
            else:
                t, q, s = pose[bone]
                p = parents[bone]
                if p < 0:
                    got = (t, q, s)
                else:
                    pt, pq, ps = obj(p, f)
                    r = _q_rot(pq, t)
                    got = ((pt[0] + r[0], pt[1] + r[1], pt[2] + r[2]), _q_mul(pq, q), s)
            obj_cache[(bone, f)] = got
            return got

        missing = [names[b] for b in bone_of_track if names[b] not in tracks]
        items = []
        prev = [None] * n_tracks
        for f in range(frames):
            for k, bone in enumerate(bone_of_track):
                p = parents[bone]
                if names[bone] not in tracks:
                    t, q, s = pose[bone]
                elif p < 0:
                    t, q, s = obj(bone, f)
                else:
                    pt, pq, ps = obj(p, f)
                    ct, cq, s = obj(bone, f)
                    iq = _q_conj(pq)
                    t = _q_rot(iq, (ct[0] - pt[0], ct[1] - pt[1], ct[2] - pt[2]))
                    q = _q_mul(iq, cq)
                q = _q_norm(q)
                if prev[k] is not None and sum(a * b for a, b in zip(q, prev[k])) < 0:
                    q = tuple(-c for c in q)                 # same hemisphere as the frame before: blends turn the short way
                prev[k] = q
                items.append("(%.6f %.6f %.6f)(%.6f %.6f %.6f %.6f)(%.6f %.6f %.6f)" % (t + q + s))

        obj_start = text.rindex("<hkobject", 0, start)
        ann_end = text.index('<hkparam name="numFrames">', start)
        obj_end = text.index("</hkobject>", text.index('<hkparam name="endian">', start)) + len("</hkobject>")
        header = text[obj_start:ann_end]
        header = _unc_re.sub(r'class="hkaSplineCompressedAnimation" signature="0x[0-9a-fA-F]+"',
                             'class="hkaInterleavedUncompressedAnimation" signature="0x930af031"', header)
        header = header.replace("HK_SPLINE_COMPRESSED_ANIMATION", "HK_INTERLEAVED_ANIMATION")
        indent = "      "
        body = (header.rstrip() + "\n" + indent + '<hkparam name="transforms" numelements="%d">' % len(items) + "\n"
                + "\n".join(indent + "  " + x for x in items) + "\n" + indent + "</hkparam>\n"
                + indent + '<hkparam name="floats" numelements="0"></hkparam>\n    </hkobject>')
        with open(xml_out, "w", encoding="ascii") as f:
            f.write(text[:obj_start] + body + text[obj_end:])
        _unc_run([hkxconv, "convert", "-v", "hkx", xml_out, out_hkx])
        if not _unc_os.path.exists(out_hkx):
            raise RuntimeError("hkxconv wrote nothing")

        # check what was written before it replaces the packed clip
        _unc_run([hkxconv, "convert", "-v", "xml", out_hkx, check_xml])
        with open(check_xml, "r", encoding="ascii", errors="replace") as f:
            check = f.read()
        ann = lambda s: _unc_re.findall(r'<hkparam name="time">([^<]*)</hkparam>\s*<hkparam name="text">([^<]*)</hkparam>', s)
        if ann(check) != ann(text):
            raise RuntimeError("annotations changed in the rewrite (%d before, %d after)" % (len(ann(text)), len(ann(check))))
        m = _unc_re.search(r'<hkparam name="transforms" numelements="(\d+)">', check)
        if 'class="hkaInterleavedUncompressedAnimation"' not in check or not m or int(m.group(1)) != frames * n_tracks:
            raise RuntimeError("the rewritten clip does not read back as %d frames x %d tracks" % (frames, n_tracks))
        dur = lambda s: _unc_re.search(r'<hkparam name="duration">([^<]*)</hkparam>', s).group(1)
        if abs(float(dur(check)) - float(dur(text))) > 1e-4:
            raise RuntimeError("duration changed: %s -> %s" % (dur(text), dur(check)))
        old_size = _unc_os.path.getsize(hkx_path)
        _unc_shutil.copyfile(out_hkx, hkx_path)
        note = "%d frames x %d tracks, %d annotations, %.1f KB -> %.1f KB" % (
            frames, n_tracks, len(ann(check)), old_size / 1024.0, _unc_os.path.getsize(hkx_path) / 1024.0)
        if missing:
            note += "; %d bones with no exported joint kept at the skeleton's pose (%s)" % (
                len(missing), ", ".join(missing[:4]) + ("..." if len(missing) > 4 else ""))
        return note
    finally:
        _unc_shutil.rmtree(work, ignore_errors=True)
# ---------------------------------------------------------------------------


# ============================================================================
# FBX PARSER AND HKX XML GENERATOR
# ============================================================================

def decode_bone_name(encoded_name):
    """Decode Maya-encoded bone names back to Skyrim format."""
    decoded = encoded_name
    decoded = decoded.replace('_s_', ' ')
    decoded = decoded.replace('_ob_', '[')
    decoded = decoded.replace('_cb_', ']')
    return decoded


def euler_to_quaternion(rx, ry, rz):
    """Convert Euler angles (degrees) to quaternion (w, x, y, z)."""
    rx = math.radians(rx)
    ry = math.radians(ry)
    rz = math.radians(rz)
    
    cx = math.cos(rx / 2)
    sx = math.sin(rx / 2)
    cy = math.cos(ry / 2)
    sy = math.sin(ry / 2)
    cz = math.cos(rz / 2)
    sz = math.sin(rz / 2)
    
    w = cx * cy * cz + sx * sy * sz
    x = sx * cy * cz - cx * sy * sz
    y = cx * sy * cz + sx * cy * sz
    z = cx * cy * sz - sx * sy * cz
    
    return (w, x, y, z)


def multiply_quaternions(q1, q2):
    """Multiply two quaternions (w, x, y, z)."""
    w1, x1, y1, z1 = q1
    w2, x2, y2, z2 = q2
    
    w = w1*w2 - x1*x2 - y1*y2 - z1*z2
    x = w1*x2 + x1*w2 + y1*z2 - z1*y2
    y = w1*y2 - x1*z2 + y1*w2 + z1*x2
    z = w1*z2 + x1*y2 - y1*x2 + z1*w2
    
    return (w, x, y, z)


def rotate_vector_by_quat(v, q):
    """Rotate a vector by a quaternion."""
    w, x, y, z = q
    vx, vy, vz = v
    
    t = [
        2 * (y * vz - z * vy),
        2 * (z * vx - x * vz),
        2 * (x * vy - y * vx)
    ]
    
    return [
        vx + w * t[0] + y * t[2] - z * t[1],
        vy + w * t[1] + z * t[0] - x * t[2],
        vz + w * t[2] + x * t[1] - y * t[0]
    ]


# FbxTime::EMode values as written in GlobalSettings "TimeMode"
FBX_TIME_MODE_FPS = {
    0: 30.0, 1: 120.0, 2: 100.0, 3: 60.0, 4: 50.0, 5: 48.0, 6: 30.0, 7: 30.0,
    8: 29.97, 9: 29.97, 10: 25.0, 11: 24.0, 12: 1000.0, 13: 23.976,
    15: 96.0, 16: 72.0, 17: 59.94, 18: 119.88,
}


def fbx_frame_rate(content, default=30):
    """Frame rate an ASCII FBX was saved at (GlobalSettings TimeMode / CustomFrameRate).

    Whole rates come back as int so frame counts and the HKX frameRate stay
    integers; 29.97 and the like stay float.
    """
    fps = None
    m = re.search(r'P:\s*"TimeMode",\s*"enum",\s*"",\s*"",\s*(\d+)', content)
    if m:
        mode = int(m.group(1))
        if mode == 14:
            c = re.search(r'P:\s*"CustomFrameRate",\s*"double",\s*"Number",\s*"",\s*(-?[\d.eE+-]+)', content)
            if c and float(c.group(1)) > 0:
                fps = float(c.group(1))
        else:
            fps = FBX_TIME_MODE_FPS.get(mode)
    if not fps:
        return default
    return int(round(fps)) if abs(fps - round(fps)) < 1e-6 else fps


# blender-hkx packs only 30 fps ("Unsupported frame rate" otherwise). A clip
# baked at another rate is packed as its N frames at 30 fps, then
# retime_packed_hkx scales the packed times by 30 / fps: hkaAnimation
# duration, the spline block and frame durations, annotation times and an
# extracted-motion duration. Spline keys are in frame units and stay as they
# are. Layout: Havok 2010.2 packfile, 64-bit (Skyrim SE) only.
BLENDER_HKX_FPS = 30


def _hkx_sections(buf):
    if struct.unpack_from('<II', buf, 0) != (0x57E0E057, 0x10C0C010):
        raise ValueError("not a Havok binary packfile")
    if buf[0x10] != 8 or buf[0x11] != 1:
        raise ValueError("retiming needs a 64-bit little-endian HKX (Skyrim SE, target AMD64)")
    secs = []
    for i in range(struct.unpack_from('<i', buf, 0x14)[0]):
        off = 0x40 + i * 0x30
        tag = bytes(buf[off:off + 19]).split(b'\0')[0].decode('ascii', 'replace')
        start, local, glob, virt, _exports, _imports, end = struct.unpack_from('<7I', buf, off + 20)
        secs.append(dict(tag=tag, start=start, local=local, glob=glob, virt=virt, end=end))
    return secs


def retime_packed_hkx(path, factor):
    """Multiply every animation time in the packed HKX at path by factor.

    Returns (old duration, new duration, annotations retimed).
    """
    buf = bytearray(open(path, 'rb').read())
    secs = _hkx_sections(buf)
    data = next(s for s in secs if s['tag'] == '__data__')
    base = data['start']
    ptrs = {}
    p, stop = base + data['local'], base + data['glob']
    while p + 8 <= stop:
        src, dst = struct.unpack_from('<ii', buf, p)
        p += 8
        if src != -1:
            ptrs[src] = dst

    def scale(off):
        v = struct.unpack_from('<f', buf, off)[0]
        struct.pack_into('<f', buf, off, v * factor)
        return v

    found, old_dur, new_dur, retimed = 0, 0.0, 0.0, 0
    p, stop = base + data['virt'], base + data['end']
    while p + 12 <= stop:
        src, sec, name_off = struct.unpack_from('<iii', buf, p)
        p += 12
        if src == -1:
            continue
        n0 = secs[sec]['start'] + name_off
        name = bytes(buf[n0:buf.index(b'\0', n0)]).decode('ascii', 'replace')
        off = base + src
        if name == 'hkaSplineCompressedAnimation':
            found += 1
            old_dur = scale(off + 0x14)
            new_dur = old_dur * factor
            block = struct.unpack_from('<f', buf, off + 0x48)[0] * factor
            struct.pack_into('<f', buf, off + 0x48, block)
            struct.pack_into('<f', buf, off + 0x4C, 1.0 / block if block > 0 else 0.0)
            scale(off + 0x50)
            tracks = ptrs.get(src + 0x28)
            for t in range(struct.unpack_from('<i', buf, off + 0x30)[0] if tracks is not None else 0):
                track = tracks + t * 0x18
                anns = ptrs.get(track + 0x08)
                for a in range(struct.unpack_from('<i', buf, base + track + 0x10)[0] if anns is not None else 0):
                    scale(base + anns + a * 0x10)
                    retimed += 1
        elif name == 'hkaDefaultAnimatedReferenceFrame':
            scale(off + 0x30)
        elif name in ('hkaInterleavedUncompressedAnimation', 'hkaQuantizedAnimation'):
            raise ValueError("%s cannot be retimed, only spline-compressed clips" % name)
    if not found:
        raise ValueError("no hkaSplineCompressedAnimation in the packed HKX")
    open(path, 'wb').write(bytes(buf))
    return old_dur, new_dur, retimed


class FBXParser:
    """Parser for FBX ASCII files."""
    
    FBX_TIME_UNIT = 46186158000
    
    def __init__(self, filepath):
        self.filepath = filepath
        self.models = {}
        self.connections = []
        self.model_names = {}
        self.anim_curves = {}
        self.curve_to_node = {}
        self.node_to_model = {}
        self.frame_count = 2
        self.fps = 30
        self.frame_offset = 0
        self.original_start_frame = 0
    
    def parse(self):
        log_message("  Parsing FBX file...")
        
        with open(self.filepath, 'r', encoding='utf-8', errors='ignore') as f:
            content = f.read()
        
        log_message("    File size: %d bytes" % len(content))
        # Frames are counted at the rate the FBX was baked at (the clip fps)
        self.fps = fbx_frame_rate(content)
        log_message("    Frame rate: %s fps" % self.fps)
        
        self._parse_models(content)
        log_message("    Found %d models (bones)" % len(self.models))
        
        self._parse_connections(content)
        log_message("    Found %d connections" % len(self.connections))
        self._resolve_duplicate_names()
        
        self._parse_animation_curves(content)
        log_message("    Found %d animation curves" % len(self.anim_curves))
        
        self._parse_animation_connections(content)
        self._apply_stack_range(content)
        log_message("    Found %d curve-to-node mappings" % len(self.curve_to_node))
        
        if self.frame_offset > 0:
            log_message("    Original frame range: %d-%d (offset by %d to start at 0)" % 
                       (self.original_start_frame, self.original_start_frame + self.frame_count - 1, self.frame_offset))
        log_message("    Animation: %d frames at %d fps" % (self.frame_count, self.fps))
        
        return True
    
    def _apply_stack_range(self, content):
        """
        Align the clip to the FBX AnimationStack range (LocalStart..LocalStop).

        The Hax exporter bakes the clip range into the stack, but curves on
        nodes outside the exported skeleton (rig controls pulled in by
        Include Children / Input Connections) can carry keys over the whole
        Maya timeline. Left alone they stretch the clip and make the min-key
        normalization start at Maya frame 0 instead of the clip start.
        Keys are re-based so frame 0 == LocalStart and the frame count is
        exactly the stack length.
        """
        m = re.search(r'AnimationStack:.*?"LocalStop",\s*"KTime",\s*"Time",\s*"",\s*(-?\d+)', content, re.DOTALL)
        if not m:
            return
        stop_frame = int(round((int(m.group(1)) / self.FBX_TIME_UNIT) * self.fps))
        ms = re.search(r'AnimationStack:.*?"LocalStart",\s*"KTime",\s*"Time",\s*"",\s*(-?\d+)', content, re.DOTALL)
        # FBX omits LocalStart when it is 0
        start_frame = int(round((int(ms.group(1)) / self.FBX_TIME_UNIT) * self.fps)) if ms else 0
        stack_frames = stop_frame - start_frame + 1
        if stack_frames < 2:
            return
        # Keys were normalized so that the earliest key is frame 0; move them
        # so that LocalStart is frame 0 instead.
        shift = start_frame - self.frame_offset
        if shift:
            for cd in self.anim_curves.values():
                cd['keys'] = [(f - shift, v) for f, v in cd['keys']]
        self.frame_offset = start_frame
        self.original_start_frame = start_frame
        self.stack_start_frame = start_frame
        if stack_frames != self.frame_count:
            print("Using AnimationStack range %d-%d: %d frames (curves spanned %d)"
                  % (start_frame, stop_frame, stack_frames, self.frame_count))
        self.frame_count = stack_frames

    def _parse_models(self, content):
        model_pattern = r'Model:\s*(\d+),\s*"Model::([^"]+)",\s*"LimbNode"\s*\{([^}]*(?:\{[^}]*\}[^}]*)*)\}'
        
        for match in re.finditer(model_pattern, content, re.MULTILINE | re.DOTALL):
            model_id = match.group(1)
            raw_name = match.group(2)
            properties_block = match.group(3)
            
            model_name = decode_bone_name(raw_name)
            self.model_names[model_id] = model_name
            
            model_data = {
                'name': model_name,
                'translation': [0.0, 0.0, 0.0],
                'rotation': [0.0, 0.0, 0.0],
                'scale': [1.0, 1.0, 1.0],
                'pre_rotation': [0.0, 0.0, 0.0]
            }
            
            trans_match = re.search(r'P:\s*"Lcl Translation"[^,]*,[^,]*,[^,]*,[^,]*,([^,]+),([^,]+),([^\n]+)', properties_block)
            if trans_match:
                try:
                    model_data['translation'] = [
                        float(trans_match.group(1)),
                        float(trans_match.group(2)),
                        float(trans_match.group(3).strip())
                    ]
                except ValueError:
                    pass
            
            rot_match = re.search(r'P:\s*"Lcl Rotation"[^,]*,[^,]*,[^,]*,[^,]*,([^,]+),([^,]+),([^\n]+)', properties_block)
            if rot_match:
                try:
                    model_data['rotation'] = [
                        float(rot_match.group(1)),
                        float(rot_match.group(2)),
                        float(rot_match.group(3).strip())
                    ]
                except ValueError:
                    pass
            
            # Lcl Scaling and PreRotation: only the AMR root motion code reads these. The root node carries
            # a -90 X pre-rotation and a scene scale; without them forward travel came out on the up axis.
            scale_match = re.search(r'P:\s*"Lcl Scaling"[^,]*,[^,]*,[^,]*,[^,]*,([^,]+),([^,]+),([^\n]+)', properties_block)
            if scale_match:
                model_data['scale'] = [
                    float(scale_match.group(1)),
                    float(scale_match.group(2)),
                    float(scale_match.group(3).strip())
                ]
            
            # Parse PreRotation
            prerot_match = re.search(r'P:\s*"PreRotation"[^,]*,[^,]*,[^,]*,[^,]*,([^,]+),([^,]+),([^\n]+)', properties_block)
            if prerot_match:
                model_data['pre_rotation'] = [
                    float(prerot_match.group(1)),
                    float(prerot_match.group(2)),
                    float(prerot_match.group(3).strip())
                ]
            
            self.models[model_id] = model_data
    
    def _resolve_duplicate_names(self):
        """
        Give joints that share a name separate identities.

        Include Children / Input Connections can pull a control-rig joint into
        the FBX with the same name as a skeleton joint (the Cloud rig has a
        WEAPON under the hand and another under Wrist_R). Everything after
        parsing looks joints up by name, so the last one read silently replaced
        the other and its transforms were exported for both. The joint that
        sits under the skeleton root keeps the name; the others get the model
        id appended, which matches no skeleton bone, so the pack step ignores
        their tracks.
        """
        by_name = {}
        for model_id, model in self.models.items():
            by_name.setdefault(model['name'], []).append(model_id)
        if not any(len(ids) > 1 for ids in by_name.values()):
            return
        parent_of = {}
        for child_id, parent_id, _child_name, _parent_name in self.connections:
            if child_id in self.models and parent_id in self.models:
                parent_of[child_id] = parent_id

        def under_skeleton_root(model_id):
            seen = 0
            current = parent_of.get(model_id)
            while current is not None and seen < 512:
                if 'Root' in self.models[current]['name']:
                    return True
                current = parent_of.get(current)
                seen += 1
            return False

        for name, ids in by_name.items():
            if len(ids) < 2:
                continue
            in_skeleton = [i for i in ids if under_skeleton_root(i)]
            keeper = in_skeleton[0] if in_skeleton else ids[0]
            for model_id in ids:
                if model_id == keeper:
                    continue
                unique = "%s#%s" % (name, model_id)
                self.models[model_id]['name'] = unique
                self.model_names[model_id] = unique
            log_message("    Joint name '%s' appears %d times; exporting the one under the skeleton root" % (name, len(ids)))

    def _parse_connections(self, content):
        conn_match = re.search(r'Connections:\s*\{([^}]*(?:\{[^}]*\}[^}]*)*)\}', content, re.DOTALL)
        if not conn_match:
            return
        
        conn_block = conn_match.group(1)
        conn_pattern = r';Model::([^,]+),\s*Model::([^\n]+)\s*\n\s*C:\s*"OO",(\d+),(\d+)'
        
        for match in re.finditer(conn_pattern, conn_block):
            child_name = match.group(1).strip()
            parent_name = match.group(2).strip()
            child_id = match.group(3)
            parent_id = match.group(4)
            self.connections.append((child_id, parent_id, child_name, parent_name))
    
    def _parse_animation_curves(self, content):
        curve_header_pattern = r'AnimationCurve:\s*(\d+),\s*"[^"]*",\s*""'
        
        raw_curves = {}
        all_frames = []
        
        header_matches = list(re.finditer(curve_header_pattern, content))
        for idx, header_match in enumerate(header_matches):
            curve_id = header_match.group(1)
            start_pos = header_match.end()
            # Curve block runs to the next AnimationCurve header. A fixed window
            # truncated long baked clips (400 keys is ~5 KB of KeyTime alone),
            # which silently dropped every curve and left a 2-frame static pose.
            if idx + 1 < len(header_matches):
                region_end = header_matches[idx + 1].start()
            else:
                region_end = len(content)
            search_region = content[start_pos:region_end]
            
            time_match = re.search(r'KeyTime:\s*\*\d+\s*\{\s*a:\s*([^\}]+)\}', search_region)
            value_match = re.search(r'KeyValueFloat:\s*\*\d+\s*\{\s*a:\s*([^\}]+)\}', search_region)
            
            if time_match and value_match:
                times_str = time_match.group(1).strip()
                values_str = value_match.group(1).strip()
                
                try:
                    times = [int(t.strip()) for t in times_str.split(',') if t.strip()]
                    values = [float(v.strip()) for v in values_str.split(',') if v.strip()]
                    
                    keys = []
                    for t, v in zip(times, values):
                        frame = int(round((t / self.FBX_TIME_UNIT) * self.fps))
                        keys.append((frame, v))
                        all_frames.append(frame)
                    
                    raw_curves[curve_id] = {'keys': keys}
                except (ValueError, IndexError):
                    pass
        
        if all_frames:
            min_frame = min(all_frames)
            max_frame = max(all_frames)
            self.original_start_frame = min_frame
            self.frame_offset = min_frame
            
            for curve_id, curve_data in raw_curves.items():
                normalized_keys = []
                for frame, value in curve_data['keys']:
                    normalized_frame = frame - min_frame
                    normalized_keys.append((normalized_frame, value))
                self.anim_curves[curve_id] = {'keys': normalized_keys}
            
            self.frame_count = max(2, max_frame - min_frame + 1)
        else:
            self.anim_curves = raw_curves
    
    def _parse_animation_connections(self, content):
        conn_match = re.search(r'Connections:\s*\{([^}]*(?:\{[^}]*\}[^}]*)*)\}', content, re.DOTALL)
        if not conn_match:
            return
        
        conn_block = conn_match.group(1)
        
        node_to_model_pattern = r';AnimCurveNode::([TRS]),\s*Model::([^\n]+)\s*\n\s*C:\s*"OP",(\d+),(\d+),\s*"Lcl\s*(Translation|Rotation|Scaling)"'
        
        for match in re.finditer(node_to_model_pattern, conn_block):
            node_type = match.group(1)
            raw_bone_name = match.group(2).strip()
            node_id = match.group(3)
            
            model_id = match.group(4)
            # The connection names its model by id. Using the id keeps the
            # curves of joints that share a name apart, and keeps a non-joint
            # node (a control curve or locator) from feeding a joint of the
            # same name.
            if model_id in self.model_names:
                bone_name = self.model_names[model_id]
            else:
                bone_name = decode_bone_name(raw_bone_name)
                if any(m['name'] == bone_name for m in self.models.values()):
                    continue
            
            self.node_to_model[node_id] = {
                'bone_name': bone_name,
                'type': node_type,
            }
        
        curve_to_node_pattern = r'C:\s*"OP",(\d+),(\d+),\s*"d\|([XYZ])"'
        
        for match in re.finditer(curve_to_node_pattern, conn_block):
            curve_id = match.group(1)
            node_id = match.group(2)
            axis = match.group(3)
            
            self.curve_to_node[curve_id] = {
                'node_id': node_id,
                'axis': axis
            }
    
    def _model_for_bone(self, bone_name):
        """Look up parsed model data by decoded bone name."""
        if not hasattr(self, '_models_by_name'):
            self._models_by_name = {m['name']: m for m in self.models.values()}
        return self._models_by_name.get(bone_name)
    
    def _bone_curve_index(self):
        """
        bone_name -> [(type, axis_idx, curve_data, is_varying)], built once.

        get_bone_animation used to scan every curve in the file for every
        bone on every frame, which made long clips take minutes.
        """
        if getattr(self, '_curve_index', None) is None:
            index = {}
            for curve_id, curve_data in self.anim_curves.items():
                conn = self.curve_to_node.get(curve_id)
                if not conn:
                    continue
                node = self.node_to_model.get(conn['node_id'])
                if not node:
                    continue
                keys = curve_data['keys']
                first_val = keys[0][1] if keys else 0.0
                is_varying = any(abs(k[1] - first_val) > 0.001 for k in keys)
                axis_idx = {'X': 0, 'Y': 1, 'Z': 2}[conn['axis']]
                index.setdefault(node['bone_name'], []).append(
                    (node['type'], axis_idx, curve_data, is_varying))
            self._curve_index = index
        return self._curve_index

    def get_bone_animation(self, bone_name, frame):
        """
        Get local TRS for a bone at a frame.

        Starts from the bind pose so channels without curves keep their
        static value; axes that have a curve are sampled. 'is_animated' is
        True when any curve on the bone actually changes value.
        """
        result = {
            'translation': [0.0, 0.0, 0.0],
            'rotation': [0.0, 0.0, 0.0],
            'scale': [1.0, 1.0, 1.0],
            'is_animated': False
        }
        model = self._model_for_bone(bone_name)
        if model is not None:
            result['translation'] = list(model['translation'])
            result['rotation'] = list(model['rotation'])
            result['scale'] = list(model['scale'])

        for ctype, axis_idx, curve_data, is_varying in self._bone_curve_index().get(bone_name, ()):
            if is_varying:
                result['is_animated'] = True
            value = self._sample_curve_data(curve_data, frame)
            if ctype == 'T':
                result['translation'][axis_idx] = value
            elif ctype == 'R':
                result['rotation'][axis_idx] = value
            elif ctype == 'S':
                result['scale'][axis_idx] = value

        return result

    def _sample_curve_data(self, curve_data, frame):
        """Sample a curve at a frame: exact key, nearest end, or linear interpolation."""
        keys = curve_data['keys']
        if not keys:
            return 0.0
        frames = curve_data.get('_frames')
        if frames is None or len(frames) != len(keys):
            frames = [k[0] for k in keys]
            curve_data['_frames'] = frames
        i = bisect.bisect_left(frames, frame)
        if i < len(frames) and frames[i] == frame:
            return keys[i][1]
        if i <= 0:
            return keys[0][1]
        if i >= len(frames):
            return keys[-1][1]
        f0, v0 = keys[i - 1]
        f1, v1 = keys[i]
        t = (frame - f0) / float(f1 - f0)
        return v0 + t * (v1 - v0)

    def _sample_curve(self, keys, frame):
        """Kept for compatibility; see _sample_curve_data."""
        return self._sample_curve_data({'keys': keys}, frame)

    def has_animation(self):
        return len(self.anim_curves) > 0 and self.frame_count > 2
    
    def build_hierarchy(self):
        children_of = {}
        parent_of = {}
        
        for child_id, parent_id, child_name, parent_name in self.connections:
            if child_id in self.models:
                if parent_id not in children_of:
                    children_of[parent_id] = []
                children_of[parent_id].append(child_id)
                parent_of[child_id] = parent_id
        
        root_ids = []
        for model_id in self.models:
            parent_id = parent_of.get(model_id)
            if parent_id is None or parent_id not in self.models:
                root_ids.append(model_id)
        
        def build_tree(model_id):
            model = self.models[model_id]
            children = children_of.get(model_id, [])
            return {
                'id': model_id,
                'name': model['name'],
                'translation': model['translation'],
                'rotation': model['rotation'],
                'scale': model['scale'],
                'pre_rotation': model['pre_rotation'],
                'children': [build_tree(cid) for cid in children if cid in self.models]
            }
        
        return [build_tree(rid) for rid in root_ids]


def compute_world_transforms_for_frame(hierarchy, frame, parser, bind_transforms):
    frame_transforms = {}
    
    def compute_bone(bone_data, parent_world_trans, parent_world_rot):
        bone_name = bone_data['name']
        
        # Sampled local TRS for this frame. Channels without curves come
        # back as the bind-pose value. Translation must be animated too:
        # the COM/pelvis drop on a run start and root motion on
        # NPC Root [Root] both live in translation curves.
        anim_data = parser.get_bone_animation(bone_name, frame)
        local_trans = anim_data['translation']
        local_quat = euler_to_quaternion(
            anim_data['rotation'][0],
            anim_data['rotation'][1],
            anim_data['rotation'][2]
        )
        
        if parent_world_trans is not None:
            rotated_trans = rotate_vector_by_quat(local_trans, parent_world_rot)
            world_trans = [
                parent_world_trans[0] + rotated_trans[0],
                parent_world_trans[1] + rotated_trans[1],
                parent_world_trans[2] + rotated_trans[2]
            ]
            world_quat = multiply_quaternions(parent_world_rot, local_quat)
        else:
            world_trans = [0.0, 0.0, 0.0]
            world_quat = (1.0, 0.0, 0.0, 0.0)
        
        frame_transforms[bone_name] = (world_trans, world_quat)
        
        for child in bone_data.get('children', []):
            compute_bone(child, world_trans, world_quat)
    
    for bone in hierarchy:
        compute_bone(bone, None, None)
    
    return frame_transforms



def append_annotations_xml(anim_elem, annotations, num_frames):
    """
    Write annotations into the blender-hkx <animation> element.

    blender-hkx packs each one onto the root bone's annotation track as
    <annotation><int name="frame">N</int><string name="text">..</string></annotation>
    with time = frame / 30. Frames outside [0, num_frames) are dropped.

    Args:
        anim_elem: the <animation> element
        annotations: iterable of (frame:int, text:str), frames relative to clip start
        num_frames: clip length in frames

    Returns:
        int: number of annotations written
    """
    written = 0
    for frame, text in sorted(annotations, key=lambda a: a[0]):
        frame = int(round(frame))
        text = str(text).strip()
        if not text or frame < 0 or frame >= num_frames:
            continue
        a = ET.SubElement(anim_elem, 'annotation')
        ET.SubElement(a, 'int', name='frame').text = str(frame)
        ET.SubElement(a, 'string', name='text').text = text
        written += 1
    return written

# ============================================================================
# AMR ROOT MOTION (Animation Motion Revolution)
# ============================================================================
# Skyrim never reads the root bone's transform for actor movement, and this
# converter pins the root node ("NPC") at the origin. Any travel animated on
# that node is turned into AMR annotations instead:
#   <time> animmotion X Y Z     cumulative translation reached at <time>
#   <time> animrotation DEG     cumulative yaw reached at <time>
# Values are in the character's own frame at the first frame of the clip
# (Z up, +Y forward, game units: scene travel divided by the root's scale), which is what AMR feeds to the engine as
# extracted motion. AMR interpolates linearly between keys from an implicit
# zero at time 0, so keys are only written where the motion bends.
# If the node has no curves or never moves, nothing is written.

ROOT_MOTION_NODE_NAMES = ('NPC',)
ROOT_MOTION_MIN_TRANSLATION = 0.25   # game units over the whole clip
ROOT_MOTION_MIN_ROTATION = 0.5       # degrees over the whole clip
ROOT_MOTION_TOLERANCE = 0.5          # allowed linear-interpolation drift between keys (game units / degrees)
# The engine measures clip motion as position(t) - position(t - one frame) every frame, also while a
# finished single-play clip is held on its last frame (MCO holds attacks there). If the final segment
# still slopes, the actor creeps after the animation ends, the engine starts and stops locomotion on its
# own, and the walk clips flicker. So the position is held over the last frames: the clip always ends on
# a flat segment. Drift in those frames (small settling of the NPC node) is dropped.
ROOT_MOTION_SETTLE_FRAMES = 2


def _rm_quat_conjugate(q):
    w, x, y, z = q
    return (w, -x, -y, -z)


def _rm_yaw_degrees(q):
    """Rotation about +Z (right-handed) of a (w, x, y, z) quaternion, in degrees."""
    w, x, y, z = q
    return math.degrees(math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)))


def _rm_format(value):
    text = '%.4f' % value
    text = text.rstrip('0').rstrip('.')
    return text if text not in ('', '-0') else '0'


def _rm_simplify_keys(values, tolerance):
    """Indices to keep so that linear interpolation between kept samples never
    drifts more than tolerance from the dropped ones. Index 0 is always kept,
    so is the last index."""
    n = len(values)
    keep = [0]
    last = 0
    for i in range(1, n):
        span = float(i - last)
        ok = True
        for j in range(last + 1, i):
            t = (j - last) / span
            for c in range(len(values[j])):
                interp = values[last][c] + (values[i][c] - values[last][c]) * t
                if abs(interp - values[j][c]) > tolerance:
                    ok = False
                    break
            if not ok:
                break
        if not ok:
            keep.append(i - 1)
            last = i - 1
    if keep[-1] != n - 1:
        keep.append(n - 1)
    return keep


def collect_root_motion_annotations(hierarchy, parser, log=None):
    """
    Build AMR animmotion / animrotation annotations from the animated travel
    of the root node. Returns a list of (frame, text) pairs, empty when the
    root does not move.
    """
    say = log or (lambda m: None)
    if not hierarchy or parser.frame_count < 2:
        return []
    root = next((b for b in hierarchy if b['name'] in ROOT_MOTION_NODE_NAMES), hierarchy[0])
    name = root['name']
    samples = [parser.get_bone_animation(name, f) for f in range(parser.frame_count)]
    if not any(s['is_animated'] for s in samples):
        say("  Root motion: '%s' has no animated curves, no AMR annotations" % name)
        return []
    model = parser._model_for_bone(name) or {}
    pre = model.get('pre_rotation') or [0.0, 0.0, 0.0]
    q_pre = euler_to_quaternion(pre[0], pre[1], pre[2])
    # The root's own scale sits between the scene and the skeleton (this rig: 2.54), so the node's
    # travel is in scene units. Dividing by that scale gives the game units the skeleton uses.
    root_scale = [abs(c) if abs(c) > 1e-6 else 1.0 for c in (model.get('scale') or [1.0, 1.0, 1.0])]

    def world_rotation(sample):
        r = sample['rotation']
        return multiply_quaternions(q_pre, euler_to_quaternion(r[0], r[1], r[2]))

    t0 = samples[0]['translation']
    q0_inv = _rm_quat_conjugate(world_rotation(samples[0]))
    translations = []
    yaws = []
    for s in samples:
        delta = [s['translation'][i] - t0[i] for i in range(3)]
        local = rotate_vector_by_quat(delta, q0_inv)
        translations.append([local[i] / root_scale[i] for i in range(3)])
        q_rel = multiply_quaternions(q0_inv, world_rotation(s))
        yaws.append([_rm_yaw_degrees(q_rel)])
    for i in range(1, len(yaws)):          # unwrap so a long turn does not jump at 180
        while yaws[i][0] - yaws[i - 1][0] > 180.0:
            yaws[i][0] -= 360.0
        while yaws[i][0] - yaws[i - 1][0] < -180.0:
            yaws[i][0] += 360.0
    n = len(translations)
    settle = min(ROOT_MOTION_SETTLE_FRAMES, n - 1)          # frame from which the position is held
    hold_from = n - 1 - settle
    for series in (translations, yaws):
        for i in range(hold_from + 1, n):
            series[i] = list(series[hold_from])
    max_translation = max(max(abs(c) for c in v) for v in translations)
    max_yaw = max(abs(v[0]) for v in yaws)
    result = []
    if max_translation >= ROOT_MOTION_MIN_TRANSLATION:
        keys = sorted(set(_rm_simplify_keys(translations, ROOT_MOTION_TOLERANCE)) | {hold_from, n - 1})
        for k in [k for k in keys if k > 0]:   # frame 0 is AMR's implicit zero
            v = translations[k]
            result.append((k, 'animmotion %s %s %s' % (_rm_format(v[0]), _rm_format(v[1]), _rm_format(v[2]))))
    else:
        say("  Root motion: '%s' moves %.2f units over the clip, below %.2f, no animmotion written" % (name, max_translation, ROOT_MOTION_MIN_TRANSLATION))
    if max_yaw >= ROOT_MOTION_MIN_ROTATION:
        keys = sorted(set(_rm_simplify_keys(yaws, ROOT_MOTION_TOLERANCE)) | {hold_from, n - 1})
        for k in [k for k in keys if k > 0]:
            result.append((k, 'animrotation %s' % _rm_format(yaws[k][0])))
    else:
        say("  Root motion: '%s' turns %.2f degrees over the clip, below %.2f, no animrotation written" % (name, max_yaw, ROOT_MOTION_MIN_ROTATION))
    if result:
        say("  Root motion: %d AMR annotations from '%s' (travel %.1f game units after root scale %.3g, yaw %.1f deg)" % (len(result), name, max_translation, root_scale[1], max_yaw))
    return result


def read_hkx_bone_names(skeleton_path):
    """
    Names stored in a skeleton HKX, for matching track names by case.

    The packfile keeps bone names as plain null-terminated strings, so every
    printable string in the file is collected; class and member names come
    along but only matter if a joint has the same name in another case.
    """
    try:
        with open(skeleton_path, 'rb') as f:
            data = f.read()
    except (IOError, OSError):
        return set()
    return set(m.decode('ascii') for m in re.findall(b'[\x20-\x7e]{2,}', data))


TRACK_NAME_ALIASES = {'Camera3rd': 'Camera3rd [Cam3]'}


def match_skeleton_track_names(bone_names, skeleton_bone_names):
    """
    bone name -> track name, with the skeleton's spelling where only case differs.

    blender-hkx pairs a track with a skeleton bone by exact name. A joint
    named WEAPON never matched the skeleton's Weapon, so that bone was packed
    with its rest pose on every frame. A name is only changed when the
    skeleton has exactly one spelling of it and no other exported joint
    already uses that spelling.
    """
    result = dict((name, name) for name in bone_names)
    # Rigs whose joint name is not the skeleton bone's name at all (2026-11-08): the Skyrim_Basemesh rig names its
    # third-person camera joint plain "Camera3rd", the skeleton's bone is "Camera3rd [Cam3]". Without this the
    # animated-camera track (StartAnimatedCamera / BlendedAnimatedCamera) never pairs with the bone.
    taken_alias = set(bone_names)
    for name in bone_names:
        alias = TRACK_NAME_ALIASES.get(name)
        if alias and alias not in taken_alias and (not skeleton_bone_names or alias in skeleton_bone_names):
            result[name] = alias
            taken_alias.add(alias)
            log_message("    Track '%s' written as '%s' (alias)" % (name, alias))
    if not skeleton_bone_names:
        return result
    by_lower = {}
    for name in skeleton_bone_names:
        by_lower.setdefault(name.lower(), []).append(name)
    taken = set(bone_names) | set(result.values())
    for name in bone_names:
        if name in skeleton_bone_names or result[name] != name:
            continue
        candidates = by_lower.get(name.lower(), [])
        if len(candidates) == 1 and candidates[0] not in taken:
            result[name] = candidates[0]
            taken.add(candidates[0])
            log_message("    Track '%s' written as '%s' to match the skeleton" % (name, candidates[0]))
    return result


def generate_hkx_xml(hierarchy, parser, annotations=None, skeleton_bone_names=None):
    has_anim = parser.has_animation()
    num_frames = parser.frame_count if has_anim else 2
    fps = parser.fps
    
    log_message("  Generating XML with %d frames at %d fps" % (num_frames, fps))
    
    root = ET.Element('blender-hkx', version='1')
    
    ET.SubElement(root, 'int', name='frames').text = str(num_frames)
    # Always 30: the packed HKX is retimed to the clip's fps afterwards
    ET.SubElement(root, 'int', name='frameRate').text = str(BLENDER_HKX_FPS)
    ET.SubElement(root, 'bool', name='additive').text = 'false'
    
    skeleton_elem = ET.SubElement(root, 'skeleton', name='0')
    ET.SubElement(skeleton_elem, 'string', name='referenceFrame').text = 'OBJECT'
    
    all_bones = []
    bone_transforms = {}
    
    def add_bone(parent_elem, bone_data, parent_world_trans=None, parent_world_rot=None, is_root=False):
        bone_elem = ET.SubElement(parent_elem, 'bone', name=bone_data['name'])
        
        local_trans = bone_data['translation']
        rot = bone_data['rotation']
        
        if is_root:
            world_trans = [0.0, 0.0, 0.0]
            world_quat = (1.0, 0.0, 0.0, 0.0)
        else:
            local_quat = euler_to_quaternion(rot[0], rot[1], rot[2])
            
            if parent_world_trans is not None and parent_world_rot is not None:
                rotated_trans = rotate_vector_by_quat(local_trans, parent_world_rot)
                world_trans = [
                    parent_world_trans[0] + rotated_trans[0],
                    parent_world_trans[1] + rotated_trans[1],
                    parent_world_trans[2] + rotated_trans[2]
                ]
                world_quat = multiply_quaternions(parent_world_rot, local_quat)
            else:
                world_trans = local_trans
                world_quat = local_quat
        
        transform_text = "%s %s %s %s %s %s %s 1 1 1" % (
            world_trans[0], world_trans[1], world_trans[2],
            world_quat[0], world_quat[1], world_quat[2], world_quat[3]
        )
        
        ET.SubElement(bone_elem, 'transform', name='ref').text = transform_text
        all_bones.append(bone_data['name'])
        bone_transforms[bone_data['name']] = (world_trans, world_quat)
        
        for child in bone_data.get('children', []):
            add_bone(bone_elem, child, world_trans, world_quat, is_root=False)
    
    for bone in hierarchy:
        add_bone(skeleton_elem, bone, None, None, is_root=True)
    
    log_message("    Added %d bones to skeleton" % len(all_bones))
    
    anim_elem = ET.SubElement(root, 'animation', name='0')
    
    anim_skeleton_root = 'NPC Root [Root]'
    if hierarchy:
        for child in hierarchy[0].get('children', []):
            if 'Root' in child['name']:
                anim_skeleton_root = child['name']
                break
    
    ET.SubElement(anim_elem, 'string', name='skeleton').text = anim_skeleton_root
    ET.SubElement(anim_elem, 'string', name='referenceFrame').text = 'BONE'
    
    excluded_bones = {'NPC', 'CharacterBumper'}
    
    bind_transforms_dict = {}
    for bone_name in all_bones:
        bind_pos, bind_quat = bone_transforms.get(bone_name, ([0,0,0], (1,0,0,0)))
        bind_transforms_dict[bone_name] = (bind_pos, bind_quat)
    
    frame_world_transforms = {}
    if has_anim:
        log_message("    Computing hierarchical world transforms...")
        for frame in range(num_frames):
            frame_world_transforms[frame] = compute_world_transforms_for_frame(
                hierarchy, frame, parser, bind_transforms_dict
            )
    
    animated_bone_count = 0
    total_keyframes = 0
    track_names = match_skeleton_track_names(all_bones, skeleton_bone_names)
    
    for bone_name in all_bones:
        if bone_name in excluded_bones:
            continue
        
        track_elem = ET.SubElement(anim_elem, 'track', name=track_names[bone_name], type='transform')
        
        bind_transform_str = "%s %s %s %s %s %s %s 1 1 1" % (
            bone_transforms[bone_name][0][0], bone_transforms[bone_name][0][1], bone_transforms[bone_name][0][2],
            bone_transforms[bone_name][1][0], bone_transforms[bone_name][1][1], 
            bone_transforms[bone_name][1][2], bone_transforms[bone_name][1][3]
        )
        
        bone_has_animation = False
        
        for frame in range(num_frames):
            if has_anim and frame in frame_world_transforms:
                if bone_name in frame_world_transforms[frame]:
                    world_pos, world_quat = frame_world_transforms[frame][bone_name]
                    transform_text = "%s %s %s %s %s %s %s 1 1 1" % (
                        world_pos[0], world_pos[1], world_pos[2],
                        world_quat[0], world_quat[1], world_quat[2], world_quat[3]
                    )
                    
                    anim_data = parser.get_bone_animation(bone_name, frame)
                    if anim_data['is_animated']:
                        bone_has_animation = True
                else:
                    transform_text = bind_transform_str
            else:
                transform_text = bind_transform_str
            
            ET.SubElement(track_elem, 'transform', name=str(frame)).text = transform_text
            total_keyframes += 1
        
        if bone_has_animation:
            animated_bone_count += 1
    
    log_message("    Animation tracks: %d bones with animation" % animated_bone_count)
    
    if annotations:
        n = append_annotations_xml(anim_elem, annotations, num_frames)
        log_message("    Annotations embedded: %d" % n)
    
    rough_string = ET.tostring(root, encoding='unicode')
    reparsed = minidom.parseString(rough_string)
    xml_content = reparsed.toprettyxml(indent="\t")
    
    return xml_content


def check_fbx_format(fbx_path):
    try:
        with open(fbx_path, 'rb') as f:
            header = f.read(20)
        if header.startswith(b'Kaydara FBX Binary'):
            return "BINARY"
        elif header.startswith(b'; FBX') or b'FBX' in header:
            return "ASCII"
        else:
            return "UNKNOWN"
    except Exception as e:
        return "ERROR: %s" % str(e)


def load_sequence_sidecar(fbx_path):
    """Member ranges of a sequence export, written by the exporter next to the FBX, or None."""
    path = os.path.splitext(fbx_path)[0] + ".sequence.json"
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'r') as f:
            data = json.load(f)
        segments = data.get("segments") or []
        log_message("  Sequence export: %d member ranges (%s)" % (
            len(segments), ", ".join("%d-%d -> %d" % (s["from"][0], s["from"][1], s["to"][0]) for s in segments)))
        return segments
    except Exception as e:
        log_message("  Could not read sequence sidecar %s: %s" % (path, str(e)))
        return None


def collect_bookmark_annotations(parser, fbx_path=None):
    """
    Read Maya timeline bookmarks and convert them to clip-relative frames.

    The parser normalizes tracks so frame 0 is the first exported key
    (parser.frame_offset, the clip start frame). Bookmarks are shifted by
    the same amount; anything outside the clip range is dropped.
    """
    if not SkyrimAnnotationCreator:
        log_message("  Annotations skipped: SkyrimAnnotationCreator module not available")
        return []
    try:
        bookmarks = SkyrimAnnotationCreator.get_maya_bookmarks()
    except Exception as e:
        log_message("  Annotations skipped: could not read bookmarks (%s)" % str(e))
        return []
    if not bookmarks:
        log_message("  No timeline bookmarks found; no annotations will be embedded")
        return []

    start = parser.frame_offset
    # Bookmarks are read in the scene's own time unit (the exporter restores
    # it before this runs), while the FBX was baked at parser.fps. Convert
    # scene frames to export frames before removing the clip start.
    scene_fps = float(parser.fps)
    try:
        import maya.mel as _mel
        queried = float(_mel.eval('currentTimeUnitToFPS'))
        if queried > 0:
            scene_fps = queried
    except Exception:
        pass
    to_export = float(parser.fps) / scene_fps
    segments = load_sequence_sidecar(fbx_path) if fbx_path else None
    result = []
    for bm in sorted(bookmarks, key=lambda b: b['frame']):
        export_frame = bm['frame'] * to_export
        if segments is not None:
            # A sequence export: only bookmarks inside a member range survive,
            # moved along with that range
            moved = None
            for seg in segments:
                if seg["from"][0] - 0.5 <= export_frame <= seg["from"][1] + 0.5:
                    moved = seg["to"][0] + (export_frame - seg["from"][0])
                    break
            if moved is None:
                log_message("  Skipping bookmark '%s' at Maya frame %s: not inside a member clip of the sequence"
                            % (str(bm['text']).strip(), bm['frame']))
                continue
            export_frame = moved
        frame = int(round(export_frame - start))
        text = str(bm['text']).strip()
        if not text:
            continue
        if frame < 0 or frame >= parser.frame_count:
            log_message("  Skipping bookmark '%s' at Maya frame %s: outside clip range %d-%d"
                        % (text, bm['frame'], start, start + parser.frame_count - 1))
            continue
        log_message("  Annotation: frame %d (%.3fs) '%s'" % (frame, frame / float(parser.fps), text))
        result.append((frame, text))
    return result


def process_exported_files(fbx_paths):
    """Process exported FBX files - convert to HKX."""
    log_message("")
    log_message("=" * 70)
    log_message("SKYRIM HKX CONVERSION - STARTING")
    log_message("=" * 70)
    
    if not fbx_paths:
        log_message("No FBX files to convert")
        return True
    
    log_message("Files to convert: %d" % len(fbx_paths))
    
    settings = load_settings()
    tool_path = settings.get("hkxToolPath", "")
    skeleton = settings.get("skeleton", "Skeleton.hkx")
    target = settings.get("targetGame", "AMD64")
    keep_xml = settings.get("keepXml", False)
    embed_annotations = settings.get("embedAnnotations", True)
    hkanno_path = settings.get("hkannoPath", "")
    
    log_message("  Tool Path: %s" % (tool_path if tool_path else "<NOT SET>"))
    log_message("  Skeleton: %s" % skeleton)
    log_message("  Target: %s" % target)
    log_message("  Embed Annotations: %s" % embed_annotations)
    
    if not tool_path:
        log_message("ERROR: HKX Tool Path is not set!")
        cmds.warning("Skyrim HKX conversion skipped: Tool path not set")
        return False
    
    blender_hkx = os.path.join(tool_path, "blender-hkx.exe")
    skeleton_path = os.path.join(tool_path, skeleton)
    
    missing = []
    if not os.path.exists(blender_hkx):
        missing.append("blender-hkx.exe")
    if not os.path.exists(skeleton_path):
        missing.append(skeleton)
    
    if missing:
        log_message("ERROR: Missing files: %s" % ", ".join(missing))
        cmds.warning("Skyrim HKX conversion failed: Missing files")
        return False
    
    successful = []
    failed = []
    
    for idx, fbx_path in enumerate(fbx_paths):
        log_message("")
        log_message("-" * 50)
        log_message("FILE %d/%d: %s" % (idx+1, len(fbx_paths), os.path.basename(fbx_path)))
        log_message("-" * 50)
        
        try:
            if not os.path.exists(fbx_path):
                log_message("  ERROR: File not found!")
                failed.append(os.path.basename(fbx_path))
                continue
            
            fbx_format = check_fbx_format(fbx_path)
            if fbx_format == "BINARY":
                log_message("  ERROR: FBX is BINARY format - must be ASCII!")
                failed.append(os.path.basename(fbx_path))
                continue
            
            base_name = os.path.splitext(fbx_path)[0]
            hkx_path = base_name + ".hkx"
            xml_path = base_name + "_temp.xml"
            
            # Parse FBX
            log_message("  [STEP 1] Parsing FBX...")
            parser = FBXParser(fbx_path)
            parser.parse()
            
            hierarchy = parser.build_hierarchy()
            if not hierarchy:
                log_message("  ERROR: No bones found!")
                failed.append(os.path.basename(fbx_path))
                continue
            
            # Collect Maya timeline bookmarks as annotations. They go straight
            # into the blender-hkx XML, which packs them onto the root bone's
            # annotation track. No hkanno64 / HCT round trip needed.
            annotations = []
            if embed_annotations:
                annotations = collect_bookmark_annotations(parser, fbx_path)
            # AMR root motion from the animated travel of the root node (nothing if it never moves)
            annotations = list(annotations) + collect_root_motion_annotations(hierarchy, parser, log=log_message)

            # Generate XML
            log_message("  [STEP 2] Generating XML...")
            xml_content = generate_hkx_xml(hierarchy, parser, annotations=annotations, skeleton_bone_names=read_hkx_bone_names(skeleton_path))
            
            with open(xml_path, 'w', encoding='utf-8') as f:
                f.write(xml_content)
            
            # Pack to HKX
            log_message("  [STEP 3] Packing to HKX...")
            retime = float(BLENDER_HKX_FPS) / parser.fps if parser.fps != BLENDER_HKX_FPS else None
            if retime and target != 'AMD64':
                log_message("  \u2717 FAILED: %s fps clips need target AMD64 (Skyrim SE); export at 30 fps for %s"
                            % (parser.fps, target))
                failed.append(os.path.basename(fbx_path))
                continue
            cmd = [blender_hkx, 'pack', target, xml_path, hkx_path, skeleton_path]
            
            startupinfo = None
            if sys.platform == 'win32':
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = subprocess.SW_HIDE
            
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=tool_path,
                startupinfo=startupinfo,
                timeout=60
            )
            
            # Clean up XML
            if keep_xml:
                final_xml = base_name + ".xml"
                try:
                    if os.path.exists(final_xml):
                        os.remove(final_xml)
                    os.rename(xml_path, final_xml)
                except:
                    pass
            else:
                try:
                    os.remove(xml_path)
                except:
                    pass
            
            if result.returncode == 0 and os.path.exists(hkx_path) and retime:
                try:
                    old_dur, new_dur, n_ann = retime_packed_hkx(hkx_path, retime)
                    log_message("  Retimed to %s fps: %.3f s -> %.3f s, %d annotations"
                                % (parser.fps, old_dur, new_dur, n_ann))
                except Exception as e:
                    log_message("  \u2717 FAILED: could not retime the HKX to %s fps: %s" % (parser.fps, e))
                    os.remove(hkx_path)
                    failed.append(os.path.basename(fbx_path))
                    continue
            # Uncompressed output for this clip (its "Unc" tick in the exporter, or the process setting): the packed clip
            # is rewritten from the same XML. Any failure leaves the packed clip in place and says so here.
            if result.returncode == 0 and os.path.exists(hkx_path) and uncompressed_requested(fbx_path, settings):
                if retime:
                    log_message("  \u2717 Uncompressed output SKIPPED: only 30 fps clips are supported, this one is %s fps. "
                                "The compressed clip is kept." % parser.fps)
                else:
                    hkxconv = find_hkxconv(settings, tool_path)
                    if not hkxconv:
                        log_message("  \u2717 Uncompressed output SKIPPED: hkxconv.exe not found (set hkxconvPath in the Skyrim "
                                    "process settings, or put hkxconv.exe in the HKX tool folder). The compressed clip is kept.")
                    else:
                        try:
                            note = write_uncompressed_hkx(hkx_path, xml_content, skeleton_path, hkxconv)
                            log_message("  Rewritten uncompressed (interleaved): %s" % note)
                        except Exception as e:
                            log_message("  \u2717 Uncompressed output FAILED: %s. The compressed clip is kept." % e)
            if result.returncode == 0 and os.path.exists(hkx_path):
                output_size = os.path.getsize(hkx_path)
                log_message("  ✓ Created HKX: %.1f KB" % (output_size/1024))
                
                if annotations:
                    log_message("  Annotations packed into HKX: %d" % len(annotations))
                
                successful.append(os.path.basename(fbx_path))
            else:
                log_message("  ✗ FAILED: blender-hkx error")
                if result.stderr:
                    log_message("    %s" % result.stderr.strip())
                failed.append(os.path.basename(fbx_path))
                
        except Exception as e:
            log_message("  ✗ FAILED: %s" % str(e))
            failed.append(os.path.basename(fbx_path))
    
    # Summary
    log_message("")
    log_message("=" * 70)
    log_message("CONVERSION COMPLETE: %d successful, %d failed" % (len(successful), len(failed)))
    log_message("=" * 70)
    
    if PYSIDE_VERSION:
        try:
            parent = HaxExporterSettings.maya_main_window() if HaxExporterSettings else None
        except:
            parent = None
        
        msg = "HKX Conversion Complete\n\n"
        msg += "Successful: %d\n" % len(successful)
        msg += "Failed: %d\n" % len(failed)
        
        if failed:
            msg += "\nFailed files:\n• " + "\n• ".join(failed)
        
        QtWidgets.QMessageBox.information(parent, "Skyrim HKX Conversion", msg)
    
    return len(failed) == 0


# Register this export process with the settings system
if PYSIDE_VERSION and HaxExporterSettings:
    HaxExporterSettings.register_export_process(
        PROCESS_ID,
        PROCESS_NAME,
        SkyrimSettingsWidget,
        process_exported_files
    )
    log_message("Registered Skyrim export process")
