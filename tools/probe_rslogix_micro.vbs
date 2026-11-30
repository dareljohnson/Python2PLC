' Dump the installed RSLogix Micro automation facts this project needs.
'
' Run it from an Administrator command prompt. RSLogix Micro's COM server refuses
' to instantiate from a non-elevated process on this machine (0x800702E4,
' ERROR_ELEVATION_REQUIRED), so a normal shell cannot run this probe.
'
'   cscript //nologo tools\probe_rslogix_micro.vbs C:\tmp\rslogix_micro_probe.txt
'
' It creates the application object, lists its processor-type enum, opens the
' installed MicroLogix 1100 sample read-only, dumps every rung through
' GetRungAsAscii, and quits without saving. Nothing is written back to the sample.
Option Explicit

Dim fso, out, app, project, programs, ladder
Dim types, descriptions, count, i, j, rungs, path, destination

Set fso = CreateObject("Scripting.FileSystemObject")
If WScript.Arguments.Count >= 1 Then
  destination = WScript.Arguments(0)
Else
  destination = fso.GetSpecialFolder(2) & "\rslogix_micro_probe.txt"
End If
Set out = fso.CreateTextFile(destination, True, True) ' Unicode

out.WriteLine "RSLogix Micro automation probe"
out.WriteLine "output=" & destination

On Error Resume Next
Set app = CreateObject("RSLogix500.Application")
If Err.Number <> 0 Then
  out.WriteLine "CREATE_ERR " & Err.Number & " " & Err.Description
  out.Close
  WScript.Quit 1
End If
out.WriteLine "CREATED " & TypeName(app)
Err.Clear
out.WriteLine "Version=" & app.Version
out.WriteLine "ProVersion=" & app.ProVersion
Err.Clear
app.Visible = False
If Err.Number <> 0 Then
  out.WriteLine "VISIBLE_ERR " & Err.Number & " " & Err.Description
  Err.Clear
End If

count = app.GetProcessorTypes(types, descriptions)
If Err.Number <> 0 Then
  out.WriteLine "PROCESSORS_ERR " & Err.Number & " " & Err.Description
  Err.Clear
Else
  out.WriteLine "ProcessorTypes=" & count
  For i = 0 To count - 1
    out.WriteLine "  " & types(i) & " = " & descriptions(i)
  Next
End If

path = "C:\Program Files (x86)\Rockwell Software\RSLogix Micro English\Samples\" & _
       "DRIVE_CONTROL_ML1100_PF4CLASS-EN-DRV_CTRL-C0_04.RSS"
Err.Clear
Set project = app.FileOpen(path, False, False, False)
If Err.Number <> 0 Then
  out.WriteLine "OPEN_ERR " & Err.Number & " " & Err.Description
  Err.Clear
ElseIf project Is Nothing Then
  out.WriteLine "OPEN_ERR project is Nothing"
Else
  out.WriteLine "Opened=" & path
  Set programs = project.ProgramFiles
  If Err.Number <> 0 Then
    out.WriteLine "PROGRAMFILES_ERR " & Err.Number & " " & Err.Description
    Err.Clear
  Else
    out.WriteLine "ProgramFiles=" & programs.Count
    For i = 1 To programs.Count
      Set ladder = programs.Item(i)
      If Err.Number <> 0 Then
        out.WriteLine "  PROGRAM(" & i & ")_ERR " & Err.Number & " " & Err.Description
        Err.Clear
      Else
        out.WriteLine "  ProgramFile " & i & " Name=" & ladder.Name
        rungs = ladder.NumberOfRungs
        If Err.Number <> 0 Then
          out.WriteLine "    RUNGCOUNT_ERR " & Err.Number & " " & Err.Description
          Err.Clear
        Else
          out.WriteLine "    Rungs=" & rungs
          For j = 0 To rungs - 1
            out.WriteLine "    Rung(" & j & ")=" & ladder.GetRungAsAscii(j)
          Next
        End If
      End If
    Next
  End If
End If

Err.Clear
app.Quit
If Err.Number <> 0 Then
  out.WriteLine "QUIT_ERR " & Err.Number & " " & Err.Description
End If
out.WriteLine "done"
out.Close
WScript.Echo "wrote " & destination
