Option Explicit
On Error Resume Next
Dim shell, fso, root, command, result, shortcutPath, iconPath, shortcut
Set shell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
root = fso.GetParentFolderName(WScript.ScriptFullName)
shortcutPath = root & "\Personal File Workbench.lnk"
iconPath = root & "\src\personal_file_manager\assets\app-icon-blue.ico"
If Not fso.FileExists(shortcutPath) And fso.FileExists(iconPath) Then
  Set shortcut = shell.CreateShortcut(shortcutPath)
  shortcut.TargetPath = shell.ExpandEnvironmentStrings("%SystemRoot%\System32\wscript.exe")
  shortcut.Arguments = Chr(34) & WScript.ScriptFullName & Chr(34)
  shortcut.WorkingDirectory = root
  shortcut.IconLocation = iconPath & ",0"
  shortcut.Description = "Personal File Workbench"
  shortcut.Save
End If
command = "py -3.12 """ & root & "\scripts\launcher.py"""
result = shell.Run(command, 0, True)
If Err.Number <> 0 Then
  MsgBox "Python 3.12 was not found. Install Python 3.12 with Add Python to PATH enabled, then try again.", 16, "Personal File Workbench"
ElseIf result <> 0 Then
  MsgBox "The workbench could not start. Check the graphical error message and your network connection, then try again.", 16, "Personal File Workbench"
End If
