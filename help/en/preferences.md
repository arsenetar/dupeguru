# Preferences

The General tab of the Options dialog shows options specific to the currently selected
Application Mode (Standard, Music, or Picture) and changes when another mode is selected.

**Tags to scan:**

: When using the **Tags** scan type, you can select the tags that will be used for comparison.

**Word weighting:**

: See {ref}`word-weighting`.

**Match similar words:**

: See {ref}`similarity-matching`.

**Match pictures of different dimensions:**

: If you check this box, pictures of different dimensions will be allowed in the same
  duplicate group.

**Match rotated pictures (max rotation):**

: Choose how much rotation is allowed between matched pictures. **Off** (the default) only
  matches pictures with the same orientation. **Up to 90°** also matches pictures rotated a
  quarter turn either way, which covers photos rotated by their camera; **Up to 180°** adds
  upside-down pictures. **All orientations** additionally matches mirrored pictures. Larger
  settings compare more orientations per picture pair, so matching is slower. Only the upright
  block grid is stored in the picture cache; rotated variants are derived during matching, so
  this setting does not multiply the cache database size.

(filter-hardness)=

**Filter Hardness:**

: The threshold needed for two files to be considered duplicates. A lower value means more
  duplicates. The meaning of the threshold depends on the scanning type (see {doc}`scan`).
  Only works for {ref}`worded <worded-scan>` and {ref}`picture blocks <picture-blocks-scan>`
  scans.

**Picture analysis workers:**

: Maximum number of worker processes used for Picture mode analysis and chunk comparison.
  **Automatic** uses all available CPU cores. Lower this value if dupeGuru makes the system
  too busy or if a very large photo library uses too much memory.

**Use faster picture downscale:** (General preferences tab)

: Downscale supported picture formats before extracting picture blocks to speed up analysis.
  JPEG uses Pillow's reduced-scale decoding; HEIC/HEIF/AVIF can use an embedded thumbnail when
  the optional `pillow-heif` plugin is installed; other formats (PNG, WebP, GIF, BMP, TIFF,
  JPEG XL) are decoded normally. This is on by default; disabling it restores full-resolution
  decoding. Enabling it can result in a ~1% difference in results: matched pairs near the
  threshold may appear or disappear and scores may differ by about a point. Downscaled analysis
  uses a separate picture cache
  (`cached_pictures_draft.db`) so full-resolution and downscaled blocks are never mixed.

**Checkering in Results table:** (Display tab, General Interface group)

: Alternate row background colors in the Results table, similar to the Directories list.
  This is on by default. The **Group checkering** option in the Result Table section (only
  available when checkering is enabled) alternates colors between duplicate groups instead
  of every row. Reference rows use the reference background color below, which defaults to
  the default background color.

**Use dark style:** (Display tab, Windows only)

: On Windows, forces the dark Fusion palette. On other platforms this option is not shown
  and the platform theme is used as-is.

**External tools:** (Tools preferences tab)

: Tools that the context menu offers on result files as **Open with …** entries (the first
  nine also get number-key shortcuts 1–9; the rest are under an overflow **Open with ...**
  submenu). The first row is the fixed diff tool: it cannot be removed, and an empty
  command uses the automatically detected diff tool (Git's configured diff tool, otherwise
  meld/kdiff3/kompare/vimdiff). A tool is a command with placeholders: `%a` is the
  selected file path, `%f` its name, `%x` its extension, `%b` its stem, `%d` its
  directory, and likewise `%A`/`%F`/`%X`/`%B`/`%D` for the group's reference file;
  `%T` is the tool name, `%O` its options, and `%%` a literal percent. The editor's
  **Run in** selector (also switchable directly in the Tools table's Mode column) chooses
  **Detached** (background, no console), **Terminal** (opens the system terminal emulator
  and keeps it open after the command finishes so output stays visible), or **Console**
  (shows the command's output in a dupeGuru text box that stays open after completion,
  remembers its last window size, and closes on Esc or the Close button). Double-clicking
  (or pressing Enter on) a text file runs the first enabled tool; picture files open the
  comparison pop-up instead, and other files open with their associated application.

**Debug mode / Profile scan operation / Logs location:** (Advanced preferences tab, Debug section)

: Debug options are grouped in the Debug section of the Advanced tab. **Debug mode** adds
  detailed debug logging after a restart; **Profile scan operation** records scan stage timings
  and saves a `.profile` file for performance analysis; the logs link opens the application
  data folder.

**Clear Picture Cache / Clear File Hash Cache:**

: Buttons on the Advanced preferences tab remove the picture analysis block and match caches
  (`cached_pictures.db`) and/or the file hash cache (`hash_cache.db`). Clearing them forces
  the corresponding data to be recomputed on the next scan. These actions are disabled while a
  scan or other operation is running.

**Can mix file kind:**

: If you check this box, duplicate groups are allowed to have files with different extensions. If
  you don't check it, well, they aren't!

**Ignore duplicates hardlinking to the same file:**

: If this option is enabled, dupeGuru will verify duplicates to see if they refer to the same
  [inode]. If they do, they will not be considered duplicates. (Only for OS X and Linux)

**Use regular expressions when filtering:**

: If you check this box, the filtering feature will treat your filter query as a
  **regular expression**. Explaining them is beyond the scope of this document. A good place to
  start learning it is [regular-expressions.info].

**Remove empty folders after delete or move:**

: When this option is enabled, folders are deleted after a file is deleted or moved and the folder
  is empty.

**Partially hash files bigger than:**

: Only used by the **Contents** and **Folders** scan types. Files bigger than this size are first
  compared by samples taken from a few places in them, so files that differ there are never read
  in full. This saves time on big files of the same size. Files whose samples match are still
  compared in full.

**Copy and Move:**

: Determines how the Copy and Move operations (in the Action menu) will behave.

- **Right in destination:** All files will be sent directly in the selected destination, without
  trying to recreate the source path at all.
- **Recreate relative path:** The source file's path will be re-created in the destination folder up
  to the root selection in the Directories panel. For example, if you added
  `/Users/foobar/SomeFolder` to your Directories panel and you move
  `/Users/foobar/SomeFolder/SubFolder/SomeFile.ext` to the destination
  `/Users/foobar/MyDestination`, the final destination for the file will be
  `/Users/foobar/MyDestination/SubFolder` (`SomeFolder` has been trimmed from source's path in
  the final destination.).
- **Recreate absolute path:** The source file's path will be re-created in the destination folder in
  its entirety. For example, if you move `/Users/foobar/SomeFolder/SubFolder/SomeFile.ext` to the
  destination `/Users/foobar/MyDestination`, the final destination for the file will be
  `/Users/foobar/MyDestination/Users/foobar/SomeFolder/SubFolder`.

In all cases, dupeGuru nicely handles naming conflicts by prepending a number to the destination
filename if the filename already exists in the destination.

(custom-command)=

**Custom Command:**

: This preference determines the command that will be invoked by the "Invoke Custom Command"
  action. You can invoke any external application through this action. This can be useful if,
  for example, you have a nice diffing application installed.

The command is saved in Preferences and runs once for each selected row. Use `%d` for the
selected file and `%r` for its reference. If the selected row is the reference, both paths are
the same. dupeGuru passes the paths as literal arguments; quotes around a standalone placeholder
are optional for the examples below. Quote the executable path if it contains spaces.

On Linux and macOS, the command runs in `/bin/sh`. You can use environment variables, pipes,
redirection, and command chaining, for example:

```
diff -u %d %r | less
```

On Windows, native executables receive separate arguments without going through `cmd.exe`. For
example:

```
"C:\Program Files\SuperDiffProg\SuperDiffProg.exe" "%d" "%r"
```

Placeholders also work with simple Windows shell commands such as `type "%d"`. Windows shell
templates containing batch invocations, pipes, redirection, command chaining, or other variable
expansions cannot use `%d` and `%r` directly. Use a native executable instead if your path
contains `%` or `!`, or use a wrapper script.

For advanced commands, dupeGuru also sets the environment variables `DUPEGURU_DUPE` and
`DUPEGURU_REF`. Invoke a trusted wrapper without placeholders, then read the two variables as
data inside the wrapper. This is also useful for POSIX templates with nested shell constructs
that do not accept inline placeholders. For example, a Windows command can invoke:

```
powershell.exe -NoProfile -File "C:\Tools\compare.ps1"
```

In that script, pass the variables as separate arguments, not as command text. For example:

```
& "C:\Program Files\SuperDiffProg\SuperDiffProg.exe" $env:DUPEGURU_DUPE $env:DUPEGURU_REF
```

Do not pass a selected path to a command that evaluates it as shell code.

[inode]: http://en.wikipedia.org/wiki/Inode
[regular-expressions.info]: http://www.regular-expressions.info
