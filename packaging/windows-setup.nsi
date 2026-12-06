Unicode true
RequestExecutionLevel user
SetCompressor /SOLID lzma

!include "nsDialogs.nsh"
!include "LogicLib.nsh"
!include "FileFunc.nsh"
!include "WordFunc.nsh"
!include "x64.nsh"

!define REGISTRY "Software\OpenRoom\Installations"
Name "OpenRoom ${RELEASE_VERSION} Setup and Update"
InstallDir "$LOCALAPPDATA\Programs\OpenRoom"
DirText "Choose a new or empty folder for this OpenRoom installation."
OutFile "${OUTPUT}"
Page custom ChooseAction SaveAction
Page directory ShowInstallDirectory
Page custom ChooseUpdate ConfirmUpdate
Page custom ShortcutOptions SaveShortcutOptions
Page instfiles

VIProductVersion "${RELEASE_VERSION}.0"
VIAddVersionKey "ProductName" "OpenRoom"
VIAddVersionKey "FileDescription" "OpenRoom Windows setup"
VIAddVersionKey "FileVersion" "${RELEASE_VERSION}"
VIAddVersionKey "LegalCopyright" "OpenRoom contributors"

Var Action
Var InstallChoice
Var Target
Var InstallList
Var PortableLabel
Var PortablePath
Var RegisteredUpdate
Var DesktopChoice
Var DesktopShortcut

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_OK|MB_ICONSTOP "OpenRoom requires 64-bit Windows."
        Abort
    ${EndIf}
    StrCpy $Action "install"
    StrCpy $DesktopShortcut ${BST_UNCHECKED}
    ReadEnvStr $Target "OPENROOM_UPDATE_TARGET"
    ${If} $Target != ""
        StrCpy $Action "update-on-exit"
        SetSilent silent
    ${EndIf}
FunctionEnd

Function ChooseAction
    nsDialogs::Create 1018
    Pop $0
    ${If} $0 == error
        Abort
    ${EndIf}
    ${NSD_CreateLabel} 0 0 100% 12u "What would you like to do?"
    Pop $0
    ${NSD_CreateRadioButton} 0 25u 100% 16u "Install a new copy"
    Pop $InstallChoice
    ${NSD_CreateRadioButton} 0 47u 100% 16u "Update an existing copy"
    Pop $0
    ${If} $Action == "install"
        ${NSD_Check} $InstallChoice
    ${Else}
        ${NSD_Check} $0
    ${EndIf}
    nsDialogs::Show
FunctionEnd

Function SaveAction
    ${NSD_GetState} $InstallChoice $0
    ${If} $0 == ${BST_CHECKED}
        StrCpy $Action "install"
    ${Else}
        StrCpy $Action "update"
    ${EndIf}
FunctionEnd

Function ShowInstallDirectory
    ${If} $Action != "install"
        Abort
    ${EndIf}
FunctionEnd

Function ChooseUpdate
    ${If} $Action != "update"
        Abort
    ${EndIf}
    SetRegView 64
    nsDialogs::Create 1018
    Pop $0
    ${If} $0 == error
        Abort
    ${EndIf}
    ${NSD_CreateLabel} 0 0 100% 18u "Choose a registered OpenRoom installation or browse to Launch.exe in a portable copy."
    Pop $0
    ${NSD_CreateListBox} 0 22u 100% 84u ""
    Pop $InstallList
    ${NSD_OnChange} $InstallList ClearPortable
    StrCpy $0 0
    ${Do}
        EnumRegKey $1 HKCU "${REGISTRY}" $0
        ${If} $1 == ""
            ${ExitDo}
        ${EndIf}
        ReadRegStr $2 HKCU "${REGISTRY}\$1" "InstallLocation"
        ReadRegStr $3 HKCU "${REGISTRY}\$1" "DisplayVersion"
        ${If} $2 != ""
        ${AndIf} ${FileExists} "$2\Launch.exe"
        ${AndIf} ${FileExists} "$2\VERSION"
            ${NSD_LB_AppendString} $InstallList "$3  |$2"
        ${EndIf}
        IntOp $0 $0 + 1
    ${Loop}
    ${NSD_CreateButton} 0 110u 116u 14u "Browse portable copy..."
    Pop $0
    ${NSD_OnClick} $0 BrowsePortable
    ${NSD_CreateLabel} 0 128u 100% 22u "$PortablePath"
    Pop $PortableLabel
    nsDialogs::Show
FunctionEnd

Function ClearPortable
    Pop $0
    StrCpy $PortablePath ""
    ${NSD_SetText} $PortableLabel ""
FunctionEnd

Function BrowsePortable
    Pop $0
    nsDialogs::SelectFileDialog open "" "OpenRoom launcher (Launch.exe)|Launch.exe"
    Pop $0
    ${If} $0 == ""
    ${OrIf} $0 == "error"
        Return
    ${EndIf}
    ${GetFileName} "$0" $1
    ${If} $1 != "Launch.exe"
        MessageBox MB_OK|MB_ICONEXCLAMATION "Select Launch.exe in the portable OpenRoom folder."
        Return
    ${EndIf}
    SendMessage $InstallList ${LB_SETCURSEL} -1 0
    ${GetParent} "$0" $PortablePath
    ${NSD_SetText} $PortableLabel "$PortablePath"
FunctionEnd

Function ConfirmUpdate
    StrCpy $RegisteredUpdate 0
    SendMessage $InstallList ${LB_GETCURSEL} 0 0 $0
    ${If} $0 >= 0
        ${NSD_LB_GetItemText} $InstallList $0 $1
        ${WordFind} "$1" "|" "+2" $Target
        StrCpy $RegisteredUpdate 1
    ${Else}
        StrCpy $Target "$PortablePath"
    ${EndIf}
    ${If} $Target == ""
        MessageBox MB_OK|MB_ICONEXCLAMATION "Choose a registered installation or browse to Launch.exe."
        Abort
    ${EndIf}
    MessageBox MB_YESNO|MB_DEFBUTTON2 "Update OpenRoom in this folder?$\r$\n$\r$\n$Target" IDYES confirmed
    Abort
    confirmed:
FunctionEnd

Function ShortcutOptions
    ${If} $Action == "update"
    ${AndIf} $RegisteredUpdate != 1
        Abort
    ${EndIf}
    nsDialogs::Create 1018
    Pop $0
    ${If} $0 == error
        Abort
    ${EndIf}
    ${NSD_CreateLabel} 0 0 100% 20u "OpenRoom will appear in the Start menu and can be opened from Windows Search."
    Pop $0
    ${NSD_CreateCheckbox} 0 28u 100% 16u "Create a desktop shortcut"
    Pop $DesktopChoice
    ${NSD_SetState} $DesktopChoice $DesktopShortcut
    nsDialogs::Show
FunctionEnd

Function SaveShortcutOptions
    ${NSD_GetState} $DesktopChoice $DesktopShortcut
FunctionEnd

Function CreateOpenRoomShortcuts
    SetShellVarContext current
    SetOutPath "$Target"
    ClearErrors
    CreateShortCut "$SMPROGRAMS\OpenRoom.lnk" "$Target\Launch.exe"
    ${If} ${Errors}
        MessageBox MB_OK|MB_ICONEXCLAMATION "OpenRoom is ready, but Windows could not create the Start menu shortcut. Start it from Launch.exe."
    ${EndIf}
    ${If} $DesktopShortcut == ${BST_CHECKED}
        ClearErrors
        CreateShortCut "$DESKTOP\OpenRoom.lnk" "$Target\Launch.exe"
        ${If} ${Errors}
            MessageBox MB_OK|MB_ICONEXCLAMATION "Windows could not create the desktop shortcut. Start OpenRoom from Launch.exe."
        ${EndIf}
    ${EndIf}
FunctionEnd

Section
    ${If} $Action == "install"
        StrCpy $Target "$INSTDIR"
    ${EndIf}
    ${If} $Target == ""
        SetErrorLevel 1
        Abort
    ${EndIf}
    InitPluginsDir
    SetOutPath "$PLUGINSDIR"
    File "${STAGE}/setup.pyc"
    File "/oname=OpenRoom-payload.zip" "${PAYLOAD}"
    SetOutPath "$PLUGINSDIR\runtime"
    File /r "${STAGE}/runtime/*"
    ClearErrors
    ExecWait '"$PLUGINSDIR\runtime\pythonw.exe" "$PLUGINSDIR\setup.pyc" $Action "$Target\." "$EXEPATH"' $0
    ${If} ${Errors}
        MessageBox MB_OK|MB_ICONSTOP "Windows could not start OpenRoom setup."
        SetErrorLevel 1
        Abort
    ${EndIf}
    ${If} $0 != 0
        SetErrorLevel $0
        Abort
    ${EndIf}
    ${If} $Action == "install"
    ${OrIf} $RegisteredUpdate == 1
        Call CreateOpenRoomShortcuts
    ${EndIf}
SectionEnd
