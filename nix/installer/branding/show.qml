import QtQuick

Rectangle {
    id: show
    color: "#0f211d"

    property int page: 0
    readonly property var pages: [
        ["AURA is on its way", "This downloads several gigabytes, so it depends on your connection. You can leave it running."],
        ["Made around you", "The first time you sign in, AURA asks your name, your colour and what you're into, and shapes itself to match."],
        ["Hard to break", "Every update keeps the previous version. If one goes wrong, choose the older one when the computer starts."],
        ["Your files from Windows", "If you kept Windows, its drive appears in Files, and you choose which system to start each time."]
    ]

    function onActivate() { page = 0; turn.start() }
    function onLeave() { turn.stop() }

    Timer {
        id: turn
        interval: 12000
        repeat: true
        onTriggered: show.page = (show.page + 1) % show.pages.length
    }

    Column {
        anchors.verticalCenter: parent.verticalCenter
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 56
        spacing: 14

        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            text: show.pages[show.page][0]
            color: "#ffffff"
            font.pixelSize: 34
            font.weight: Font.Light
        }
        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            text: show.pages[show.page][1]
            color: "#b9cdc6"
            font.pixelSize: 17
            lineHeight: 1.3
        }
    }
}
