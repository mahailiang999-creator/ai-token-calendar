Set objShell = CreateObject("WScript.Shell")
Set objFSO = CreateObject("Scripting.FileSystemObject")
strDir = objFSO.GetParentFolderName(WScript.ScriptFullName)
strPy = strDir & "\.venv\Scripts\pythonw.exe"
strMain = strDir & "\main.py"
objShell.CurrentDirectory = strDir
If objFSO.FileExists(strPy) Then
    objShell.Run """" & strPy & """ """ & strMain & """", 0, False
Else
    objShell.Run "pythonw.exe """ & strMain & """", 0, False
End If
