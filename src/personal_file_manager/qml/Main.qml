import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts

ApplicationWindow {
    id: window
    width: 1360; height: 840; minimumWidth: 1040; minimumHeight: 660
    visible: true; title: "个人文件工作台"; color: "#FAFBFB"
    font.family: "Microsoft YaHei, Noto Sans CJK SC, sans-serif"; font.pixelSize: 13
    property color ink: "#17283D"
    property color muted: "#718197"
    property color line: "#E1E4E7"
    property color accent: "#405B6D"
    property color accentSoft: "#ECEEEF"
    property var selectedPaths: []
    property string folderAction: ""
    property string contextPath: ""
    property bool contextIsDirectory: false
    property string pinContextPath: ""
    property int pinContextIndex: -1
    property string selectedCertificateId: ""
    property string certificateContextId: ""
    property string certificateContextName: ""
    property var archiveFolders: workbench.webDavFolders

    function icon(name) { return "../assets/icons/" + name + ".svg" }
    function navIcon(name) { return "../assets/icons/" + "nav-" + name + ".svg" }
    function selected(path) { return selectedPaths.indexOf(path) >= 0 }
    function toggle(path) {
        var next = selectedPaths.slice(); var pos = next.indexOf(path)
        if (pos < 0) next.push(path); else next.splice(pos, 1)
        selectedPaths = next
    }
    function setSelected(path, on) {
        var next = selectedPaths.slice(); var pos = next.indexOf(path)
        if (on && pos < 0) next.push(path)
        if (!on && pos >= 0) next.splice(pos, 1)
        selectedPaths = next
    }
    function clearSelection() { selectedPaths = [] }
    function selectAll(on) {
        if (!on) { clearSelection(); return }
        var next = []; for (var i = 0; i < workbench.rows.length; ++i) next.push(workbench.rows[i].relativePath)
        selectedPaths = next
    }
    function requireSelection() {
        if (selectedPaths.length) return true
        snackbar.text = "请先勾选一个或多个项目"; snackbar.open(); return false
    }
    function openRow(row) {
        if (row.isDirectory) { clearSelection(); workbench.enter(row.relativePath) }
        else workbench.openDefault(row.relativePath)
    }

    component SoftButton: Button {
        implicitHeight: 34
        background: Rectangle {
            radius: 9; color: parent.down ? "#E4E5E6" : (parent.hovered ? "#F0F1F2" : "white")
            border.color: parent.hovered ? "#C9CDD1" : line
        }
        contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; leftPadding: 12; rightPadding: 12 }
    }
    component NavButton: Button {
        property string iconSource: ""
        property bool active: false
        Layout.fillWidth: true; implicitHeight: 44; leftPadding: 14; rightPadding: 12
        hoverEnabled: true; focusPolicy: Qt.NoFocus
        background: Rectangle { radius: 11; color: parent.active ? "#E7E8EA" : (parent.hovered ? "#F0F1F2" : "transparent"); border.color: parent.active ? "#D5D7DA" : "transparent" }
        contentItem: RowLayout {
            spacing: 12
            Image { source: parent.parent.iconSource; Layout.preferredWidth: 20; Layout.preferredHeight: 20; sourceSize.width: 40; sourceSize.height: 40; fillMode: Image.PreserveAspectFit }
            Text { text: parent.parent.text; color: ink; font.weight: parent.parent.active ? Font.DemiBold : Font.Normal; Layout.fillWidth: true }
        }
    }
    component Card: Rectangle {
        property color edgeTint: "#D7E6F3"
        radius: 15; color: "#F9FFFFFF"; border.color: edgeTint
        Rectangle {
            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
            anchors.leftMargin: 16; anchors.rightMargin: 16; height: 1; radius: 1; opacity: 0.8
            gradient: Gradient { orientation: Gradient.Horizontal; GradientStop { position: 0; color: "#B9D9F5" } GradientStop { position: 0.5; color: "#D7C8F2" } GradientStop { position: 1; color: "#F2D5C5" } }
        }
    }
    component ChineseTextField: TextField {
        activeFocusOnPress: true
        selectByMouse: true
        inputMethodHints: Qt.ImhNone
    }

    RowLayout {
        anchors.fill: parent; spacing: 0
        Rectangle {
            Layout.preferredWidth: 232; Layout.fillHeight: true; color: "white"; border.color: "#EAF1F7"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 17; spacing: 6
                RowLayout {
                    Layout.fillWidth: true; Layout.bottomMargin: 15; spacing: 10
                    Image { source: "../assets/app-icon-blue.png"; Layout.preferredWidth: 62; Layout.preferredHeight: 62; sourceSize.width: 180; sourceSize.height: 180; fillMode: Image.PreserveAspectFit; smooth: true; mipmap: true }
                    ColumnLayout { spacing: 0; Text { text: "个人文件"; color: ink; font.pixelSize: 17; font.bold: true } Text { text: "WORKSPACE"; color: "#8BA3BC"; font.pixelSize: 9; font.letterSpacing: 1.1 } }
                }
                NavButton { text: "工作台"; iconSource: window.navIcon("house"); active: workbench.page === "workbench"; onClicked: { clearSelection(); workbench.showPage("workbench"); workbench.home() } }
                NavButton { text: "常驻文件夹"; iconSource: window.navIcon("star"); active: workbench.page === "pinned"; onClicked: workbench.showPage("pinned") }
                NavButton { text: "最近操作"; iconSource: window.navIcon("history"); active: workbench.page === "recent"; onClicked: workbench.showPage("recent") }
                NavButton { text: "应用回收站"; iconSource: window.navIcon("trash-2"); active: workbench.page === "trash"; onClicked: workbench.showPage("trash") }
                NavButton { text: "证照调用"; iconSource: window.navIcon("id-card"); active: workbench.page === "certificates"; onClicked: workbench.showPage("certificates") }
                NavButton { text: "打印与归档"; iconSource: window.navIcon("printer"); active: workbench.page === "print"; onClicked: workbench.showPage("print") }
                Item { Layout.fillHeight: true }
                NavButton { text: "设置与维护"; iconSource: window.navIcon("settings"); active: workbench.page === "settings"; onClicked: workbench.showPage("settings") }
                NavButton { text: "使用帮助"; iconSource: window.navIcon("circle-help"); active: workbench.page === "help"; onClicked: workbench.showPage("help") }
            }
        }

        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; color: "transparent"
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: "#EEF5FC" }
                    GradientStop { position: 0.48; color: "#FBFCFC" }
                    GradientStop { position: 1; color: "#EEF9F3" }
                }
            }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Vertical
                    GradientStop { position: 0; color: "#00FFFFFF" }
                    GradientStop { position: 0.52; color: "#E8FAFBFB" }
                    GradientStop { position: 1; color: "#FFFAFBFB" }
                }
            }
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 30; spacing: 13; visible: workbench.page === "workbench"
                Text { text: "文件工作台"; color: ink; font.pixelSize: 26; font.bold: true }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    SoftButton {
                        visible: workbench.breadcrumb !== "资料库"; text: "←  返回上一级"
                        onClicked: { clearSelection(); workbench.goUp() }
                    }
                    Text { text: workbench.breadcrumb; color: muted; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideMiddle }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    TextField { id: search; Layout.fillWidth: true; implicitHeight: 40; placeholderText: "按文件名搜索（中文可用，英文不区分大小写）"; background: Rectangle { radius: 11; color: "white"; border.color: line } onAccepted: { clearSelection(); workbench.setSearch(text) } }
                    SoftButton { text: "搜索"; onClicked: { clearSelection(); workbench.setSearch(search.text) } }
                    SoftButton { text: "刷新"; onClicked: workbench.refresh() }
                    CheckBox { text: "显示临时项"; onToggled: { clearSelection(); workbench.setShowHidden(checked) } }
                }
                Rectangle { visible: workbench.readOnly; Layout.fillWidth: true; implicitHeight: 38; radius: 9; color: "#FFF7E8"; border.color: "#ECD7A9"; Text { anchors.centerIn: parent; text: "当前分区只读或状态不安全：已整体只读，不会尝试重新挂载"; color: "#7A5C18" } }
                RowLayout {
                    spacing: 7
                    SoftButton { text: "新建文件夹"; enabled: !workbench.readOnly; onClicked: newFolderDialog.open() }
                    SoftButton { text: "复制至…"; enabled: !workbench.readOnly; onClicked: if (requireSelection()) { folderAction = "copy"; targetFolderDialog.open() } }
                    SoftButton { text: "库内移动…"; enabled: !workbench.readOnly; onClicked: if (requireSelection()) { folderAction = "move"; targetFolderDialog.open() } }
                    SoftButton { text: "批量命名"; enabled: !workbench.readOnly; onClicked: if (requireSelection()) batchRenameDialog.open() }
                    SoftButton { text: "移入应用回收站"; enabled: !workbench.readOnly; onClicked: if (requireSelection()) workbench.previewTrash(selectedPaths) }
                    Item { Layout.fillWidth: true }
                    Text { text: selectedPaths.length ? "已选 " + selectedPaths.length + " 项" : "可多选"; color: accent }
                }
                Card {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    ListView {
                        id: fileList; anchors.fill: parent; anchors.margins: 8; clip: true; spacing: 2; model: workbench.rows
                        header: Rectangle {
                            width: fileList.width; height: 38; radius: 8; color: "#F1F6FA"; z: 2
                            RowLayout { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Rectangle {
                                    Layout.preferredWidth: 18; Layout.preferredHeight: 18; radius: 5
                                    color: workbench.rows.length > 0 && selectedPaths.length === workbench.rows.length ? "#EFF7FF" : "white"
                                    border.width: 1; border.color: workbench.rows.length > 0 && selectedPaths.length === workbench.rows.length ? accent : "#AAB8C6"
                                    Text { anchors.centerIn: parent; text: "✓"; visible: workbench.rows.length > 0 && selectedPaths.length === workbench.rows.length; color: accent; font.bold: true }
                                    MouseArea { anchors.fill: parent; onClicked: window.selectAll(!(workbench.rows.length > 0 && selectedPaths.length === workbench.rows.length)) }
                                }
                                Text { text: "名称"; color: muted; Layout.fillWidth: true }
                                Text { text: "格式"; color: muted; Layout.preferredWidth: 90 }
                                Text { text: "大小"; color: muted; Layout.preferredWidth: 100 }
                                Text { text: "最后修改"; color: muted; Layout.preferredWidth: 150 }
                            }
                        }
                        delegate: Rectangle {
                            required property var modelData
                            width: fileList.width; height: 52; radius: 9
                            color: selected(modelData.relativePath) ? accentSoft : (fileHover.hovered ? "#F0F1F2" : "white")
                            border.width: fileHover.hovered ? 1 : 0
                            border.color: fileHover.hovered ? "#CED1D4" : "transparent"
                            z: fileHover.hovered ? 2 : 0
                            RowLayout { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Rectangle {
                                    Layout.preferredWidth: 18; Layout.preferredHeight: 18; radius: 5
                                    color: selected(modelData.relativePath) ? "#EFF7FF" : "white"
                                    border.width: 1; border.color: selected(modelData.relativePath) ? accent : "#AAB8C6"
                                    Text { anchors.centerIn: parent; text: "✓"; visible: selected(modelData.relativePath); color: accent; font.bold: true }
                                    MouseArea {
                                        anchors.fill: parent; acceptedButtons: Qt.LeftButton
                                        onClicked: function(mouse) { window.toggle(modelData.relativePath); mouse.accepted = true }
                                    }
                                }
                                Image { source: modelData.iconSource; Layout.preferredWidth: 25; Layout.preferredHeight: 25; sourceSize.width: 48; sourceSize.height: 48; fillMode: Image.PreserveAspectFit }
                                ColumnLayout { Layout.fillWidth: true; spacing: 1; Text { text: modelData.name; color: ink; elide: Text.ElideRight; Layout.fillWidth: true } Text { text: modelData.section; color: accent; font.pixelSize: 10 } }
                                Text { text: modelData.format; color: muted; Layout.preferredWidth: 90 }
                                Text { text: modelData.size; color: muted; Layout.preferredWidth: 100 }
                                Text { text: modelData.modified; color: muted; Layout.preferredWidth: 150 }
                            }
                            HoverHandler { id: fileHover }
                            TapHandler { acceptedButtons: Qt.LeftButton; onDoubleTapped: openRow(modelData) }
                            TapHandler { acceptedButtons: Qt.RightButton; onTapped: { contextPath = modelData.relativePath; contextIsDirectory = modelData.isDirectory; fileContextMenu.popup() } }
                        }
                        section.property: "section"
                        section.criteria: ViewSection.FullString
                        section.delegate: Rectangle {
                            required property string section
                            width: fileList.width; height: 42; color: "transparent"
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Rectangle { Layout.preferredWidth: 4; Layout.preferredHeight: 18; radius: 2; color: section.indexOf("图片") >= 0 ? "#DA8EAA" : (section.indexOf("表格") >= 0 ? "#64A98A" : (section.indexOf("PDF") >= 0 ? "#D8877D" : "#6D9DCA")) }
                                Text { text: section; color: ink; font.pixelSize: 13; font.bold: true }
                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#DFE8F0" }
                            }
                        }
                        ScrollBar.vertical: ScrollBar {}
                    }
                }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 32; spacing: 14; visible: workbench.page === "pinned"
                Text { text: "常驻文件夹"; color: ink; font.pixelSize: 26; font.bold: true }
                Text { text: "双击进入；右键调整顺序或取消固定。"; color: muted }
                Card { Layout.fillWidth: true; Layout.fillHeight: true
                    ListView { id: pinList; anchors.fill: parent; anchors.margins: 10; model: workbench.pinnedRows; spacing: 4
                        delegate: Rectangle { required property var modelData; width: pinList.width; height: 54; radius: 9; color: pinHover.hovered ? "#F1F7FC" : "white"
                            RowLayout { anchors.fill: parent; anchors.margins: 10
                                Image { source: window.icon("folder"); Layout.preferredWidth: 25; Layout.preferredHeight: 25 }
                                ColumnLayout { Layout.fillWidth: true; Text { text: modelData.name; color: ink } Text { text: modelData.modified; color: muted; font.pixelSize: 10 } }
                                Text { text: "双击进入  ·  右键管理"; color: "#8DA0B4"; font.pixelSize: 10 }
                            }
                            HoverHandler { id: pinHover }
                            TapHandler { onDoubleTapped: { workbench.showPage("workbench"); workbench.enter(modelData.relativePath) } }
                            TapHandler { acceptedButtons: Qt.RightButton; onTapped: { pinContextPath = modelData.relativePath; pinContextIndex = index; pinContextMenu.popup() } }
                        }
                    }
                }
                Text { visible: workbench.pinnedRows.length === 0; text: "还没有常驻文件夹。在工作台右键文件夹即可固定。"; color: muted; Layout.alignment: Qt.AlignHCenter }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 32; spacing: 14; visible: workbench.page === "recent"
                Text { text: "最近操作"; color: ink; font.pixelSize: 26; font.bold: true }
                Text { text: "仅显示操作类型、时间和结果，便于审计。"; color: muted }
                Card { Layout.fillWidth: true; Layout.fillHeight: true
                    ListView { id: recentList; anchors.fill: parent; anchors.margins: 10; model: workbench.recentRows; spacing: 3
                        delegate: Rectangle { required property var modelData; width: recentList.width; height: 56; radius: 8; color: index % 2 ? "#F7FAFD" : "white"
                            RowLayout { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Rectangle { Layout.preferredWidth: 4; Layout.preferredHeight: 22; radius: 2; color: modelData.status === "completed" ? "#70A98E" : "#D29A75" }
                                ColumnLayout { Layout.fillWidth: true; spacing: 2
                                    Text { text: modelData.description; color: ink; font.pixelSize: 13; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                                    Text { text: "操作类型：" + modelData.kind; color: muted; font.pixelSize: 10 }
                                }
                                Text { text: modelData.time; color: muted; font.pixelSize: 11; Layout.preferredWidth: 175; horizontalAlignment: Text.AlignRight }
                            }
                        }
                    }
                }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 32; spacing: 14; visible: workbench.page === "trash"
                RowLayout { Layout.fillWidth: true; Text { text: "应用回收站"; color: ink; font.pixelSize: 26; font.bold: true; Layout.fillWidth: true } SoftButton { text: "清空应用回收站…"; enabled: workbench.trashRows.length > 0 && !workbench.readOnly; onClicked: emptyTrashFirst.open() } }
                Text { text: "清空不会永久删除：两次确认后由系统代理移入系统回收站。"; color: muted }
                Card { Layout.fillWidth: true; Layout.fillHeight: true
                    ListView { id: trashList; anchors.fill: parent; anchors.margins: 10; model: workbench.trashRows; spacing: 4
                        delegate: Rectangle { required property var modelData; width: trashList.width; height: 58; radius: 9; color: trashHover.hovered ? "#F1F7FC" : "white"
                            RowLayout { anchors.fill: parent; anchors.margins: 10
                                Image { source: window.icon("trash-2"); Layout.preferredWidth: 24; Layout.preferredHeight: 24 }
                                ColumnLayout { Layout.fillWidth: true; Text { text: modelData.name; color: ink } Text { text: "原位置：" + modelData.originalPath + "  ·  " + modelData.deletedAt; color: muted; font.pixelSize: 10; elide: Text.ElideMiddle; Layout.fillWidth: true } }
                                SoftButton { text: "恢复到原位置"; enabled: !workbench.readOnly; onClicked: workbench.restoreToOriginal(modelData.trashId) }
                            }
                            HoverHandler { id: trashHover }
                        }
                    }
                }
                Text { visible: workbench.trashRows.length === 0; text: "应用回收站是空的"; color: muted; Layout.alignment: Qt.AlignHCenter }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 32; spacing: 14
                visible: workbench.page === "certificates"
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout { Layout.fillWidth: true; spacing: 3
                        Text { text: "证照调用"; color: ink; font.pixelSize: 26; font.bold: true }
                        Text { text: "软件自动读取本地密钥解密原图；导出副本只降低画质，不改变像素分辨率。"; color: muted }
                    }
                }
                Card {
                    Layout.fillWidth: true; implicitHeight: 108
                    RowLayout { anchors.fill: parent; anchors.margins: 18; spacing: 12
                        ColumnLayout { Layout.fillWidth: true; spacing: 4
                            Text { text: "添加证照原件照片"; color: ink; font.bold: true; font.pixelSize: 15 }
                            Text { text: "支持 JPG、PNG、WebP、BMP、TIFF，单张不超过 100 MB。"; color: muted }
                        }
                        ChineseTextField { id: certificateName; Layout.preferredWidth: 260; placeholderText: "自定义名称，例如：身份证正面" }
                        SoftButton { text: "选择照片并加密保存…"; onClicked: certificateFileDialog.open() }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.fillHeight: true; spacing: 14
                    Card {
                        Layout.preferredWidth: 430; Layout.fillHeight: true
                        ColumnLayout { anchors.fill: parent; anchors.margins: 10; spacing: 6
                            Text { text: "已保存证照"; color: ink; font.bold: true; font.pixelSize: 15; Layout.margins: 6 }
                            ListView { id: certificateList; Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4; model: workbench.certificateRows
                                delegate: Rectangle {
                                    required property var modelData
                                    width: certificateList.width; height: 62; radius: 9
                                    color: selectedCertificateId === modelData.id ? "#E7E9EA" : (certificateHover.hovered ? "#F0F1F2" : "white")
                                    border.color: selectedCertificateId === modelData.id ? "#C6CACE" : "#E6E8EA"
                                    RowLayout { anchors.fill: parent; anchors.margins: 10
                                        Image { source: window.navIcon("id-card"); Layout.preferredWidth: 24; Layout.preferredHeight: 24 }
                                        ColumnLayout { Layout.fillWidth: true; spacing: 2
                                            Text { text: modelData.name; color: ink; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                                            Text { text: "加密保存于 " + modelData.createdAt.replace("T", " "); color: muted; font.pixelSize: 10 }
                                        }
                                    }
                                    HoverHandler { id: certificateHover }
                                    TapHandler { acceptedButtons: Qt.LeftButton; onTapped: selectedCertificateId = modelData.id }
                                    TapHandler {
                                        acceptedButtons: Qt.RightButton
                                        onTapped: {
                                            certificateContextId = modelData.id
                                            certificateContextName = modelData.name
                                            certificateContextMenu.popup()
                                        }
                                    }
                                }
                            }
                            Text { visible: workbench.certificateRows.length === 0; text: "还没有证照，请先添加原件照片。"; color: muted; Layout.alignment: Qt.AlignHCenter }
                        }
                    }
                    Card {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        ColumnLayout { anchors.fill: parent; anchors.margins: 20; spacing: 11
                            Text { text: "生成带水印调用副本"; color: ink; font.bold: true; font.pixelSize: 17 }
                            Text { text: selectedCertificateId ? "已选择证照，可填写本次调用信息。" : "请先从左侧选择一张证照。"; color: muted }
                            ChineseTextField { id: certificatePurpose; Layout.fillWidth: true; placeholderText: "用途，例如：仅用于办理住房贷款" }
                            ChineseTextField { id: certificateExpiry; Layout.fillWidth: true; placeholderText: "有效期，例如：仅限 2026-09-30 前使用" }
                            RowLayout { Layout.fillWidth: true
                                Text { text: "文件大小上限"; color: ink }
                                ComboBox { id: certificateSizeLimit; model: ["300 KB", "500 KB", "1 MB", "2 MB", "5 MB"]; currentIndex: 2 }
                                Item { Layout.fillWidth: true }
                                SoftButton { text: "选择导出文件夹并预览…"; enabled: selectedCertificateId !== ""; onClicked: certificateExportFolderDialog.open() }
                            }
                            Rectangle { Layout.fillWidth: true; implicitHeight: 74; radius: 10; color: "#F2F4F3"; border.color: "#DFE4E1"
                                Text { anchors.fill: parent; anchors.margins: 12; verticalAlignment: Text.AlignVCenter; wrapMode: Text.Wrap; color: "#596560"; text: "水印使用自适应黑体（最小 28、最大 64 像素），完整的“用途 + 有效期”以 30° 斜线在全图重复 4–6 次。确认导出后，另一份 300 KB 以下副本会自动上传至指定 WebDAV 目录。" }
                            }
                            Item { Layout.fillHeight: true }
                        }
                    }
                }
            }

            ScrollView {
                id: settingsScroll; anchors.fill: parent; anchors.margins: 34
                visible: workbench.page === "settings"; contentWidth: availableWidth; clip: true
                ColumnLayout {
                width: settingsScroll.availableWidth; spacing: 16
                Text { text: "设置与维护"; color: ink; font.pixelSize: 26; font.bold: true }
                Text { text: "所有设置都在图形页面完成，无需输入代码或命令。"; color: muted }
                Card { Layout.fillWidth: true; implicitHeight: 138; ColumnLayout { anchors.fill: parent; anchors.margins: 18; Text { text: "存储位置"; color: ink; font.bold: true; font.pixelSize: 15 } Text { text: "资料库：" + workbench.libraryPath; color: muted; elide: Text.ElideMiddle; Layout.fillWidth: true } Text { text: "共享数据：" + workbench.sharedDataPath; color: muted; elide: Text.ElideMiddle; Layout.fillWidth: true } SoftButton { text: "重新选择目录…"; onClicked: workbench.resetSetup() } } }
                Card {
                    Layout.fillWidth: true; implicitHeight: 318; edgeTint: "#DCCFEC"
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 18; spacing: 8
                        RowLayout { Layout.fillWidth: true; Text { text: "WebDAV 归档"; color: ink; font.bold: true; font.pixelSize: 15; Layout.fillWidth: true } Text { text: "凭据由系统密钥环保管"; color: "#8C6BA9"; font.pixelSize: 10 } }
                        Text { text: "首次填写后只读取服务器的一级目录，归档前由你手动选择。"; color: muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
                        TextField { id: davUrl; Layout.fillWidth: true; text: workbench.webDavUrl; placeholderText: "WebDAV 服务器地址" }
                        RowLayout { Layout.fillWidth: true; TextField { id: davUser; Layout.fillWidth: true; text: workbench.webDavUsername; placeholderText: "用户名" } TextField { id: davPassword; Layout.fillWidth: true; placeholderText: "密码/应用密钥（留空保留已保存密码）"; echoMode: TextInput.Password } }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "打印快照"; color: muted; Layout.preferredWidth: 92 }
                            ComboBox {
                                id: archiveFolder; Layout.fillWidth: true; model: archiveFolders
                                displayText: currentIndex >= 0 ? currentText : (workbench.webDavSelectedFolder ? "已保存：" + workbench.webDavSelectedFolder : "请先读取并选择一级目录")
                                function restoreSavedSelection() {
                                    var saved = archiveFolders.indexOf(workbench.webDavSelectedFolder)
                                    currentIndex = saved
                                }
                                Component.onCompleted: restoreSavedSelection()
                                onModelChanged: restoreSavedSelection()
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "证照水印照片"; color: muted; Layout.preferredWidth: 92 }
                            ComboBox {
                                id: certificateFolder; Layout.fillWidth: true; model: archiveFolders
                                displayText: currentIndex >= 0 ? currentText : (workbench.webDavCertificateFolder ? "已保存：" + workbench.webDavCertificateFolder : "请先读取并选择一级目录")
                                function restoreSavedSelection() { currentIndex = archiveFolders.indexOf(workbench.webDavCertificateFolder) }
                                Component.onCompleted: restoreSavedSelection()
                                onModelChanged: restoreSavedSelection()
                            }
                        }
                        RowLayout { Layout.fillWidth: true; Item { Layout.fillWidth: true }
                            SoftButton { text: "保存凭据并读取目录"; onClicked: workbench.saveWebDavTarget(davUrl.text, davUser.text, davPassword.text, "") }
                            SoftButton { text: "保存两个存储位置"; enabled: archiveFolder.currentIndex >= 0 && certificateFolder.currentIndex >= 0; onClicked: workbench.saveWebDavTargets(davUrl.text, davUser.text, davPassword.text, archiveFolder.currentText, certificateFolder.currentText) }
                        }
                    }
                }
                Card { Layout.fillWidth: true; implicitHeight: 112; edgeTint: "#C9E4DE"; RowLayout { anchors.fill: parent; anchors.margins: 18; spacing: 16
                    ColumnLayout { Layout.fillWidth: true; spacing: 4
                        Text { text: "功能组件"; color: ink; font.bold: true; font.pixelSize: 15 }
                        Text { text: "打印、摄像头扫码等较大组件按需安装，可显著减少基础程序体积。"; color: muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
                    }
                    SoftButton { text: "管理打印/扫码组件…"; onClicked: workbench.openFeatureInstaller() }
                } }
                Card { Layout.fillWidth: true; implicitHeight: 104; RowLayout { anchors.fill: parent; anchors.margins: 18; ColumnLayout { Layout.fillWidth: true; Text { text: "一键自检"; color: ink; font.bold: true; font.pixelSize: 15 } Text { text: "检查配置、数据库、资料库权限和文件代理。"; color: muted } } SoftButton { text: "立即检查"; onClicked: workbench.runSelfCheck() } } }
                Card { Layout.fillWidth: true; implicitHeight: 128; RowLayout { anchors.fill: parent; anchors.margins: 18; ColumnLayout { Layout.fillWidth: true; Text { text: "本地更新与回滚"; color: ink; font.bold: true; font.pixelSize: 15 } Text { text: "当前运行：" + workbench.runtimeVersion; color: accent; font.pixelSize: 11 } Text { text: workbench.canRollbackProgram ? "可回滚至：" + workbench.previousRuntimeVersion : "当前没有可用的上一版程序"; color: muted } Text { text: "更新与回滚只切换程序，不覆盖资料、配置和数据库。"; color: muted } } ColumnLayout { SoftButton { text: "选择并安装更新包…"; onClicked: updateDialog.open() } SoftButton { text: "回滚至上一个版本"; enabled: workbench.canRollbackProgram; onClicked: rollbackConfirmDialog.open() } } } }
                Item { Layout.preferredHeight: 12 }
                }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 34; spacing: 15; visible: workbench.page === "print"
                Text { text: "打印与归档"; color: ink; font.pixelSize: 26; font.bold: true }
                Text { text: "Windows 可发起打印；Windows 和 Linux 都可配置归档、查询与上传。"; color: muted }
                Card { Layout.fillWidth: true; implicitHeight: 105; RowLayout { anchors.fill: parent; anchors.margins: 18; ColumnLayout { Layout.fillWidth: true; Text { text: "创建打印任务"; color: ink; font.bold: true; font.pixelSize: 15 } Text { text: "选择 Word 或 PDF；原件不会被修改。"; color: muted } } SoftButton { text: "选择文档…"; onClicked: printFileDialog.open() } } }
                Card { Layout.fillWidth: true; implicitHeight: 148; edgeTint: "#CBE5DB"; ColumnLayout { anchors.fill: parent; anchors.margins: 18; spacing: 8
                    RowLayout { Layout.fillWidth: true; Text { text: "扫码查询与离线队列"; color: ink; font.bold: true; font.pixelSize: 15; Layout.fillWidth: true } Text { text: "Windows / Linux"; color: "#548D77"; font.pixelSize: 10 } }
                    Text { text: "可使用摄像头扫码，也可粘贴二维码文本查询归档。"; color: muted }
                    RowLayout { Layout.fillWidth: true
                        SoftButton { text: workbench.scanBusy ? "摄像头扫码中…" : "◎  打开摄像头扫码"; enabled: !workbench.scanBusy; onClicked: workbench.scanQrFromCamera() }
                        TextField { id: qrPayload; Layout.fillWidth: true; placeholderText: "或粘贴二维码内容" }
                        SoftButton { text: "查询"; onClicked: workbench.lookupQr(qrPayload.text) }
                        SoftButton { text: "重试上传"; onClicked: workbench.retryUploads() }
                    }
                } }
                Card { Layout.fillWidth: true; Layout.fillHeight: true; edgeTint: "#D7E6F3"
                    ColumnLayout { anchors.fill: parent; anchors.margins: 10; spacing: 4
                        Text { text: "扫码详情"; color: ink; font.bold: true; font.pixelSize: 15; Layout.leftMargin: 8; Layout.topMargin: 4 }
                        Rectangle { Layout.fillWidth: true; implicitHeight: 38; radius: 8; color: "#F1F4F6"
                            RowLayout { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                Text { text: "文件名"; color: muted; Layout.fillWidth: true }
                                Text { text: "扫描页 / 总页"; color: muted; Layout.preferredWidth: 110 }
                                Text { text: "生成时网络环境"; color: muted; Layout.preferredWidth: 210 }
                                Text { text: "生成时间"; color: muted; Layout.preferredWidth: 175 }
                                Text { text: "记录来源"; color: muted; Layout.preferredWidth: 90 }
                            }
                        }
                        ListView { id: scanDetailList; Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 3; model: workbench.scanLookupRows
                            delegate: Rectangle { required property var modelData; required property int index; width: scanDetailList.width; height: 50; radius: 8; color: index % 2 ? "#F8F9FA" : "white"; border.color: "#E2E7EB"
                                RowLayout { anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                    Text { text: modelData.name; color: ink; Layout.fillWidth: true; elide: Text.ElideMiddle }
                                    Text { text: modelData.page; color: accent; Layout.preferredWidth: 110 }
                                    Text { text: modelData.network; color: ink; Layout.preferredWidth: 210; elide: Text.ElideRight }
                                    Text { text: modelData.startedAt; color: muted; Layout.preferredWidth: 175 }
                                    Text { text: modelData.source; color: "#548D77"; Layout.preferredWidth: 90 }
                                }
                            }
                        }
                        Text { visible: workbench.scanLookupRows.length === 0; text: "扫码或粘贴二维码后，这里会显示查询结果；不下载 PDF，不生成本地详情缓存。"; color: muted; Layout.alignment: Qt.AlignHCenter; Layout.bottomMargin: 12 }
                    }
                }
            }

            ColumnLayout {
                anchors.fill: parent; anchors.margins: 34; spacing: 14; visible: workbench.page === "help"
                Text { text: "使用帮助"; color: ink; font.pixelSize: 26; font.bold: true }
                Text { text: "日常使用只需双击桌面启动图标，不需要编写代码。"; color: muted }
                Repeater { model: [
                    ["1  浏览与搜索", "双击文件夹进入，双击文件用系统默认程序打开；搜索只检查名称。"],
                    ["2  多选与右键", "使用复选框多选。右键可在系统文件管理器查看或复制路径。"],
                    ["3  批量命名", "选中多个文件，勾选命名字段和分隔符，先看预览再确认。"],
                    ["4  回收站", "移入后可在左侧恢复；清空需两次确认并移入系统回收站。"],
                    ["安全原则", "默认不覆盖；移动仅限资料库内；写操作先预览再由独立系统代理执行。"]
                ]; delegate: Card { required property var modelData; Layout.fillWidth: true; implicitHeight: 78; ColumnLayout { anchors.fill: parent; anchors.margins: 14; Text { text: modelData[0]; color: ink; font.bold: true } Text { text: modelData[1]; color: muted; wrapMode: Text.Wrap; Layout.fillWidth: true } } } }
                Item { Layout.fillHeight: true }
            }
        }
    }

    Menu {
        id: fileContextMenu
        MenuItem { text: "在系统文件管理器查看"; onTriggered: workbench.reveal(contextPath) }
        MenuItem { text: "复制路径"; onTriggered: workbench.copyPath(contextPath) }
        MenuSeparator { visible: contextIsDirectory }
        MenuItem { visible: contextIsDirectory; text: "固定到常驻文件夹"; onTriggered: workbench.pinFolder(contextPath) }
    }
    Menu {
        id: pinContextMenu
        MenuItem { text: "上移"; enabled: pinContextIndex > 0; onTriggered: workbench.reorderPin(pinContextPath, pinContextIndex - 1) }
        MenuItem { text: "下移"; enabled: pinContextIndex >= 0 && pinContextIndex + 1 < workbench.pinnedRows.length; onTriggered: workbench.reorderPin(pinContextPath, pinContextIndex + 1) }
        MenuSeparator {}
        MenuItem { text: "取消固定"; onTriggered: workbench.unpinFolder(pinContextPath) }
    }
    Menu {
        id: certificateContextMenu
        MenuItem { text: "彻底删除证照原件…"; onTriggered: deleteCertificateDialog.open() }
    }
    FolderDialog { id: targetFolderDialog; title: folderAction === "copy" ? "选择复制目标" : "选择资料库内的目标目录"; onAccepted: folderAction === "copy" ? workbench.previewCopy(selectedPaths, selectedFolder.toString()) : workbench.previewMove(selectedPaths, selectedFolder.toString()) }
    FolderDialog {
        id: certificateExportFolderDialog; title: "选择带水印证照的导出文件夹"
        onAccepted: {
            var limits = [300, 500, 1024, 2048, 5120]
            workbench.previewCertificateExport(selectedCertificateId, selectedFolder.toString(), certificatePurpose.text, certificateExpiry.text, limits[certificateSizeLimit.currentIndex])
        }
    }
    FileDialog { id: updateDialog; title: "选择本地更新包"; nameFilters: ["本地更新包 (*.zip)"]; onAccepted: workbench.inspectLocalUpdate(selectedFile.toString()) }
    FileDialog { id: printFileDialog; title: "选择 Word 或 PDF"; nameFilters: ["支持的文档 (*.doc *.docx *.pdf)"]; onAccepted: workbench.createPrintTask(selectedFile.toString()) }
    FileDialog { id: certificateFileDialog; title: "选择证照原件照片"; nameFilters: ["图片 (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff)"]; onAccepted: { workbench.addCertificate(selectedFile.toString(), certificateName.text); certificateName.clear() } }
    Dialog { id: newFolderDialog; title: "新建文件夹"; modal: true; anchors.centerIn: parent; standardButtons: Dialog.Ok | Dialog.Cancel; contentItem: TextField { id: newFolderName; width: 380; placeholderText: "输入文件夹名称" } onAccepted: { workbench.previewNewFolder(newFolderName.text); newFolderName.clear() } }

    Dialog {
        id: batchRenameDialog; title: "模块化批量命名"; modal: true; anchors.centerIn: parent; width: 700; standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: ColumnLayout { spacing: 9
            Text { text: "勾选要添加的字段，按下方顺序组合；扩展名保持不变。"; color: muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
            GridLayout { columns: 2; columnSpacing: 20; rowSpacing: 5; Layout.fillWidth: true
                CheckBox { id: useCustom; text: "自定义主名"; checked: true } TextField { id: customName; Layout.fillWidth: true; enabled: useCustom.checked; placeholderText: "例如：最终成果" }
                CheckBox { id: useOriginal; text: "原文件名" } Text { text: "使用原文件主名"; color: muted }
                CheckBox { id: useProject; text: "项目文件夹名" } Text { text: "使用当前项目文件夹"; color: muted }
                CheckBox { id: useDate; text: "修改日期 YY.MM.DD" } Text { text: "取每个文件的修改时间"; color: muted }
                CheckBox { id: useVersion; text: "版本号 V01"; checked: true } Text { text: "从旧到新，最新版本号最大"; color: muted }
                CheckBox { id: useSoftware; text: "编辑软件" } ComboBox { id: software; Layout.fillWidth: true; enabled: useSoftware.checked; editable: true; model: ["WPS", "MS Office", "Adobe", ""] }
                CheckBox { id: useSequence; text: "序号"; checked: true } SpinBox { id: sequenceStart; from: 1; to: 999; value: 1; enabled: useSequence.checked }
            }
            RowLayout { Layout.fillWidth: true; Text { text: "分隔符"; color: ink } ComboBox { id: separator; model: ["_", "-", " ", "."] } CheckBox { id: groupDocuments; text: "将本次选择的 Word/PDF 设为同一版本组" } }
            Rectangle { Layout.fillWidth: true; implicitHeight: 36; radius: 8; color: accentSoft; Text { anchors.centerIn: parent; text: "顺序：自定义 → 原名 → 项目 → 日期 → 版本 → 软件 → 序号"; color: accent } }
        }
        onAccepted: {
            var tokens = []
            if (useCustom.checked) tokens.push("custom"); if (useOriginal.checked) tokens.push("original")
            if (useProject.checked) tokens.push("project"); if (useDate.checked) tokens.push("date")
            if (useVersion.checked) tokens.push("version"); if (useSoftware.checked) tokens.push("software")
            if (useSequence.checked) tokens.push("sequence")
            workbench.previewBatchRename(selectedPaths, JSON.stringify({tokens: tokens, custom: customName.text, software: software.editText, separator: separator.currentText, sequenceStart: sequenceStart.value, groupDocumentsTogether: groupDocuments.checked}))
        }
    }
    Dialog { id: emptyTrashFirst; title: "第一次确认"; modal: true; anchors.centerIn: parent; width: 500; standardButtons: Dialog.Ok | Dialog.Cancel; contentItem: Text { text: "要将应用回收站内容移入系统回收站吗？\n这不是永久删除。"; color: ink; wrapMode: Text.Wrap } onAccepted: emptyTrashSecond.open() }
    Dialog { id: emptyTrashSecond; title: "第二次确认"; modal: true; anchors.centerIn: parent; standardButtons: Dialog.Ok | Dialog.Cancel; contentItem: ColumnLayout { width: 480; Text { text: "请输入：确认移入系统回收站"; color: ink } TextField { id: emptyTrashText; Layout.fillWidth: true } } onAccepted: { workbench.emptyTrash(emptyTrashText.text); emptyTrashText.clear() } }
    Dialog {
        id: deleteCertificateDialog; title: "确认彻底删除证照"; modal: true; anchors.centerIn: parent
        width: 520; standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            width: 470; wrapMode: Text.Wrap; color: ink
            text: "将永久删除“" + certificateContextName + "”的加密原件。\n此操作不经过应用回收站，无法撤销。"
        }
        onAccepted: {
            if (selectedCertificateId === certificateContextId) selectedCertificateId = ""
            workbench.deleteCertificate(certificateContextId)
            certificateContextId = ""; certificateContextName = ""
        }
    }
    Dialog { id: previewDialog; title: "操作预览"; modal: true; anchors.centerIn: parent; width: 590; standardButtons: Dialog.Ok | Dialog.Cancel; property alias detail: previewText.text; contentItem: ScrollView { implicitHeight: 310; Text { id: previewText; width: 535; color: ink; wrapMode: Text.Wrap } } onAccepted: { workbench.commitPending(); clearSelection() } onRejected: workbench.cancelPending() }
    Dialog { id: updateConfirmDialog; title: "确认安装本地更新"; modal: true; anchors.centerIn: parent; width: 560; standardButtons: Dialog.Ok | Dialog.Cancel; property string version: ""; property string notes: ""
        contentItem: ColumnLayout { spacing: 10
            Text { text: "更新包已通过平台、文件哈希和本地测试签名验证。"; color: ink; wrapMode: Text.Wrap; Layout.fillWidth: true }
            Text { text: "版本：" + updateConfirmDialog.version; color: accent; font.bold: true }
            Text { text: "说明：" + updateConfirmDialog.notes; color: muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
            Text { text: "安装只写入独立版本目录，不覆盖 shared-data。安装后需关闭并重新打开软件。"; color: "#8C6BA9"; wrapMode: Text.Wrap; Layout.fillWidth: true }
        }
        onAccepted: workbench.installPendingUpdate()
    }
    Dialog {
        id: rollbackConfirmDialog; title: "确认回滚程序"; modal: true; anchors.centerIn: parent
        width: 540; standardButtons: Dialog.Ok | Dialog.Cancel
        contentItem: Text {
            text: "将下次启动的程序切换为 " + workbench.previousRuntimeVersion + "。\n资料、配置和数据库不会回退或删除；切换后请重启软件。"
            color: ink; wrapMode: Text.Wrap; width: 490
        }
        onAccepted: workbench.rollbackProgram()
    }
    Popup { id: snackbar; x: (window.width - width) / 2; y: window.height - height - 26; width: Math.min(650, snackText.implicitWidth + 38); height: 46; property alias text: snackText.text; closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside; background: Rectangle { radius: 11; color: "#20364D" } contentItem: Text { id: snackText; color: "white"; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter } onOpened: closeTimer.restart(); Timer { id: closeTimer; interval: 3200; onTriggered: snackbar.close() } }
    Connections {
        target: workbench
        function onNoticeRaised(message) { snackbar.text = message; snackbar.open() }
        function onErrorRaised(message) { snackbar.text = message; snackbar.open() }
        function onPreviewReady(title, detail) { previewDialog.title = title; previewDialog.detail = detail; previewDialog.open() }
        function onWebDavFoldersReady(folders) {
            archiveFolders = folders
            var saved = folders.indexOf(workbench.webDavSelectedFolder)
            if (saved >= 0) archiveFolder.currentIndex = saved
            var certificateSaved = folders.indexOf(workbench.webDavCertificateFolder)
            if (certificateSaved >= 0) certificateFolder.currentIndex = certificateSaved
        }
        function onQrScanCompleted(payload) { if (payload) qrPayload.text = payload }
        function onUpdateReady(version, notes) { updateConfirmDialog.version = version; updateConfirmDialog.notes = notes; updateConfirmDialog.open() }
    }
}
