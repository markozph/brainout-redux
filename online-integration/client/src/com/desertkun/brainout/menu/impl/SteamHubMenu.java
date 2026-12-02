package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.scenes.scene2d.ui.*;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.menu.Menu;
import com.desertkun.brainout.menu.popups.ConfirmationPopup;
import org.json.JSONArray;
import org.json.JSONObject;

/** Steam is optional: opening this screen never publishes the local hub. */
public final class SteamHubMenu extends Menu {
    private Table rooms;
    private Label status;
    private TextButton publish;
    private String mode = "idle";
    private boolean closed;

    public Table createUI() {
        Table box = new Table(BrainOutClient.Skin);
        box.setBackground("form-default");
        box.defaults().pad(6);
        box.add(new Label("Серверы Steam", BrainOutClient.Skin, "title-yellow")).pad(12).row();
        Label hint = new Label("Откройте свой хаб или выберите комнату друга. Steam должен быть запущен.", BrainOutClient.Skin, "title-small");
        hint.setWrap(true);
        box.add(hint).width(600).row();
        status = new Label("Поиск комнат…", BrainOutClient.Skin, "title-small");
        status.setWrap(true);
        box.add(status).width(600).minHeight(38).row();
        rooms = new Table(BrainOutClient.Skin);
        ScrollPane scroll = new ScrollPane(rooms, BrainOutClient.Skin, "scroll-default");
        box.add(scroll).width(620).height(230).row();
        Table actions = new Table();
        actions.defaults().height(38).pad(3);
        actions.add(HubPanel.button("Обновить", this::refresh)).width(130);
        publish = HubPanel.button("Открыть свой хаб", () -> {
            if ("host".equals(mode)) {
                pushMenu(new ConfirmationPopup("Закрыть Steam-комнату? Подключённые через Steam игроки потеряют связь.") {
                    @Override public void yes() { change("steam-close"); }
                });
            } else change("steam-publish");
        });
        actions.add(publish).width(245);
        actions.add(HubPanel.button("Назад", this::pop)).width(130);
        box.add(actions).row();
        refresh();
        return box;
    }

    private void change(String action) {
        status.setText("Обращение к Steam…");
        HomeHub.query(action, new JSONObject(), result -> {
            if (closed) return;
            if ("steam-close".equals(action)) {
                mode = "idle";
                rooms.clear();
                publish.setText("Открыть свой хаб");
                publish.setDisabled(!HomeHub.OWNER);
                status.setText("Комната закрыта. Соединение со Steam отключено. Для поиска нажмите «Обновить».");
            } else refresh();
        });
    }

    private void refresh() {
        if (closed) return;
        status.setText("Поиск комнат…");
        HomeHub.query("steam-browse", new JSONObject(), result -> {
            if (closed) return;
            mode = result.optString("mode", "idle");
            publish.setText("host".equals(mode) ? "Закрыть свою комнату" : "Открыть свой хаб");
            publish.setDisabled(!HomeHub.OWNER || "guest".equals(mode));
            JSONArray entries = result.optJSONArray("rooms");
            rooms.clear();
            int count = entries == null ? 0 : entries.length();
            String message = "host".equals(mode) ? "Ваш хаб открыт в Steam." : "guest".equals(mode) ? "Вы подключены к Steam-комнате." : "Ваш хаб не опубликован.";
            status.setText(message + " Комнат: " + count + (result.optString("error").isEmpty() ? "" : " · " + result.optString("error")));
            if (count == 0) {
                rooms.add(new Label("Пока нет открытых комнат этой версии Redux.", BrainOutClient.Skin, "title-small")).pad(18);
            }
            for (int i = 0; i < count; i++) {
                JSONObject entry = entries.getJSONObject(i);
                final String code = entry.getString("code");
                String name = entry.optString("name", "Хаб");
                if (name.length() > 38) name = name.substring(0, 38) + "…";
                TextButton button = HubPanel.button(name + " · " + entry.optString("players", "0") + " игр. · " +
                        ("match".equals(entry.optString("state")) ? "В матче" : "В хабе"), () -> {
                    pop();
                    HomeHub.changeHost("steam:" + code);
                });
                button.setDisabled(entry.optBoolean("own") || "host".equals(mode));
                rooms.add(button).width(580).height(42).pad(3).row();
            }
        });
    }

    public Object navigationKey() { return "steam-browser"; }
    public boolean lockInput() { return true; }
    public boolean escape() { pop(); return true; }
    public void onRelease() { closed = true; super.onRelease(); }
}
