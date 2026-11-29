import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Effects
import QtQuick.Layouts

ApplicationWindow {
    id: window; width: 760; height: 570; visible: true; title: "欢迎使用个人文件工作台"; color: "#ffffff"
    property color ink: "#19221f"; property color muted: "#6f7975"; property color green: "#167b5b"
    property string sharedPath: ""; property string libraryPath: ""

    component SetupCard: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 116
        radius: 14
        color: "#ffffff"
        border.color: "#e8eeeb"
        layer.enabled: true
        layer.effect: MultiEffect {
            shadowEnabled: true
            shadowColor: "#20586b63"
            shadowVerticalOffset: 3
            shadowBlur: 0.65
            blurMax: 20
        }
    }

    FolderDialog { id: sharedDialog; title: "选择或新建共享数据目录"; onAccepted: sharedPath = selectedFolder.toString() }
    FolderDialog { id: libraryDialog; title: "选择个人资料库目录"; onAccepted: libraryPath = selectedFolder.toString() }

    ColumnLayout { anchors.fill: parent; anchors.margins: 54; spacing: 18
        RowLayout { spacing: 16
            Image { Layout.preferredWidth: 58; Layout.preferredHeight: 58; sourceSize.width: 160; sourceSize.height: 160; source: "../assets/app-icon.png"; fillMode: Image.PreserveAspectFit }
            ColumnLayout { spacing: 3
                Text { text: "开始设置"; color: ink; font.pixelSize: 27; font.bold: true }
                Text { text: "只需完成一次，以后双击图标即可进入工作台"; color: muted; font.pixelSize: 13 }
            }
        }
        SetupCard {
            RowLayout { anchors.fill: parent; anchors.margins: 18; spacing: 16
                Rectangle { width: 38; height: 38; radius: 11; color: "#e7f5ef"; Text { anchors.centerIn: parent; text: "1"; color: green; font.bold: true } }
                ColumnLayout { Layout.fillWidth: true; Text { text: "共享数据目录"; color: ink; font.bold: true; font.pixelSize: 15 }
                    Text { text: sharedPath ? decodeURIComponent(sharedPath.replace("file:///", "")) : "保存设置、回收站、打印记录和备份；不要放在资料库里面"; color: muted; elide: Text.ElideMiddle; Layout.fillWidth: true }
                }
                Button { text: "选择文件夹…"; onClicked: sharedDialog.open() }
            }
        }
        SetupCard {
            RowLayout { anchors.fill: parent; anchors.margins: 18; spacing: 16
                Rectangle { width: 38; height: 38; radius: 11; color: "#e7f5ef"; Text { anchors.centerIn: parent; text: "2"; color: green; font.bold: true } }
                ColumnLayout { Layout.fillWidth: true; Text { text: "资料库目录"; color: ink; font.bold: true; font.pixelSize: 15 }
                    Text { text: libraryPath ? decodeURIComponent(libraryPath.replace("file:///", "")) : "选择需要管理的文件夹。工作台只索引名称、大小、类型和修改时间"; color: muted; elide: Text.ElideMiddle; Layout.fillWidth: true }
                }
                Button { text: "选择文件夹…"; onClicked: libraryDialog.open() }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 58; radius: 10; color: "#f2faf6"
            Text { anchors.centerIn: parent; text: "安全提示：默认不覆盖；任何写操作都要先预览、再确认，并由独立系统代理执行。"; color: green }
        }
        Item { Layout.fillHeight: true }
        Button { Layout.alignment: Qt.AlignRight; implicitWidth: 160; implicitHeight: 42; text: "完成并进入工作台"; enabled: sharedPath && libraryPath
            onClicked: setupController.configure(sharedPath, libraryPath)
        }
    }
    Popup { id: errorPopup; x: (width - 500) / 2; y: height - 95; width: 500; height: 48; background: Rectangle { radius: 10; color: "#7b2d2d" }
        property alias text: errorText.text; contentItem: Text { id: errorText; color: "white"; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; wrapMode: Text.Wrap }
    }
    Connections { target: setupController; function onErrorRaised(message) { errorPopup.text = message; errorPopup.open() } }
}
