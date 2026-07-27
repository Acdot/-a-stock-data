Option Explicit

Dim shell, launcher, command

If WScript.Arguments.Count = 0 Then
  WScript.Quit 1
End If

launcher = WScript.Arguments(0)
Set shell = CreateObject("WScript.Shell")
command = "cmd.exe /c " & Chr(34) & launcher & Chr(34)
shell.Run command, 0, False
