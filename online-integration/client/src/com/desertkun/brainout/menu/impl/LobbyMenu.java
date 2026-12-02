package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.Preferences;
import com.badlogic.gdx.graphics.Color;
import com.badlogic.gdx.graphics.Texture;
import com.badlogic.gdx.graphics.g2d.TextureRegion;
import com.badlogic.gdx.net.HttpParametersUtils;
import com.badlogic.gdx.scenes.scene2d.InputEvent;
import com.badlogic.gdx.scenes.scene2d.Touchable;
import com.badlogic.gdx.scenes.scene2d.actions.Actions;
import com.badlogic.gdx.scenes.scene2d.actions.RepeatAction;
import com.badlogic.gdx.scenes.scene2d.ui.*;
import com.badlogic.gdx.scenes.scene2d.utils.TextureRegionDrawable;
import com.badlogic.gdx.utils.Align;
import com.badlogic.gdx.utils.Scaling;
import com.desertkun.brainout.*;
import com.desertkun.brainout.client.states.CSGame;
import com.desertkun.brainout.client.states.CSQuickPlay;
import com.desertkun.brainout.components.ClientPlayerComponent;
import com.desertkun.brainout.content.GlobalConflict;
import com.desertkun.brainout.content.OwnableContent;
import com.desertkun.brainout.content.shop.ShopCart;
import com.desertkun.brainout.data.Map;
import com.desertkun.brainout.data.active.PlayerData;
import com.desertkun.brainout.data.interfaces.Watcher;
import com.desertkun.brainout.events.Event;
import com.desertkun.brainout.events.SettingsUpdatedEvent;
import com.desertkun.brainout.events.SimpleEvent;
import com.desertkun.brainout.gs.GameState;
import com.desertkun.brainout.managers.LocalizationManager;
import com.desertkun.brainout.menu.Menu;
import com.desertkun.brainout.menu.popups.AlertPopup;
import com.desertkun.brainout.menu.popups.ExitPopup;
import com.desertkun.brainout.menu.tutorial.AnchorTutorialMenu;
import com.desertkun.brainout.menu.tutorial.RichTutorialMenu;
import com.desertkun.brainout.menu.tutorial.Tutorials;
import com.desertkun.brainout.menu.ui.*;
import com.desertkun.brainout.menu.ui.Tooltip;
import com.desertkun.brainout.menu.widgets.chat.ChatWidget;
import com.desertkun.brainout.menu.widgets.chat.LobbyChatWidget;
import com.desertkun.brainout.mode.GameMode;
import com.desertkun.brainout.online.Matchmaking;
import com.desertkun.brainout.online.RoomSettings;
import com.desertkun.brainout.online.UserProfile;
import com.desertkun.brainout.utils.VersionCompare;
import org.anthillplatform.runtime.requests.Request;
import org.anthillplatform.runtime.services.*;

import java.util.HashMap;
import java.util.TimerTask;

public class LobbyMenu extends PlayerSelectionMenu
{
    @Override public Object navigationKey() { return LobbyMenu.class; }

    private Table controls;
    private RoomSettings roomSettings;
    private float checkTimer;
    private Label playersOnline;
    private TextButton findGame;
    private TextButton globalConflict;
    private TextButton chatButton;
    private TextButton quickPlay;
    private Image chatBadge;
    private Image contractsBadge;

    public LobbyMenu(ShopCart shopCart)
    {
        super(shopCart);

        this.roomSettings = new RoomSettings();
        this.roomSettings.init(BrainOutClient.ClientController.getUserProfile(), true);

        Preferences preferences = Gdx.app.getPreferences("region");
        String region = preferences.getString("region", BrainOutClient.ClientController.getMyRegion());
        this.roomSettings.setRegion(region);

        this.checkTimer = 0;
    }

    @Override
    public Table createUI()
    {
        this.controls = new Table();

        return super.createUI();
    }

    @Override
    protected void updateInfo()
    {
        super.updateInfo();

        updateControlsInfo();
        updateRoomSettings();
    }

    public void initWidgets()
    {
        LobbyChatWidget chat = new LobbyChatWidget(
            ClientConstants.Menu.Chat.OFFSET_X,
            ClientConstants.Menu.Chat.OFFSET_Y,
            ClientConstants.Menu.Chat.WIDTH,
            ClientConstants.Menu.Chat.HEIGHT);

        GameState gs = getGameState();

        if (gs == null)
            return;

        gs.getWidgets().addWidget(chat);
    }

    public void checkBanners()
    {
        BrainOutClient.Timer.schedule(new TimerTask()
        {
            @Override
            public void run()
            {
                Gdx.app.postRunnable(() -> doCheckBanners());
            }
        }, 250);
    }

    @Override
    public boolean onEvent(Event event)
    {
        switch (event.getID())
        {
            case simple:
            {
                SimpleEvent e = ((SimpleEvent) event);

                switch (e.getAction())
                {
                    case socialMessagesReceived:
                    {
                        checkSocialMessagedBadge();

                        return true;
                    }
                    case updateSocialMessages:
                    {
                        checkSocialMessagedBadge();

                        return true;
                    }
                }

                break;
            }
        }

        return super.onEvent(event);
    }

    private void checkSocialMessagedBadge()
    {
        chatBadge.clearActions();

        if (BrainOutClient.SocialController.getMessages().haveUnreadMessages())
        {
            chatBadge.setVisible(true);

            chatBadge.addAction(Actions.repeat(RepeatAction.FOREVER, Actions.sequence(
                Actions.delay(0.5f),
                Actions.run(() -> chatBadge.setVisible(!chatBadge.isVisible()))
            )));
        }
        else
        {
            chatBadge.setVisible(false);
        }

    }

    private void doCheckBanners()
    {
        Tooltip.Hide();

        getRootActor().validate();

        int childOffset = 0;

        if (!Tutorials.IsFinished("primary"))
        {
            Table node = (Table) slotsContent.getChildren().get(childOffset);

            pushMenu(new AnchorTutorialMenu(
                    node,
                    "tutorial-hint-primary", -28, -16,
                    L.get("MENU_TUTORIAL_HINT_PRIMARY"),
                    28, 190, 200, 48,
                    () -> {
                        Tutorials.Done("primary");
                        checkBanners();
                    }
            ));

            return;
        }

        if (!Tutorials.IsFinished("secondary"))
        {
            Table node = (Table) slotsContent.getChildren().get(childOffset + 1);

            pushMenu(new AnchorTutorialMenu(
                    node,
                    "tutorial-hint-secondary", -78, -16,
                    L.get("MENU_TUTORIAL_HINT_SECONDARY"),
                    28, 190, 200, 48,
                    () -> {
                        Tutorials.Done("secondary");
                        checkBanners();
                    }
            ));

            return;
        }

        if (!Tutorials.IsFinished("special-1"))
        {
            Table node = (Table) slotsContent.getChildren().get(childOffset + 2);

            pushMenu(new AnchorTutorialMenu(
                    node,
                    "tutorial-hint-special-1", -78, -16,
                    L.get("MENU_TUTORIAL_HINT_SPECIAL_1"),
                    28, 190, 200, 48,
                    () -> {
                        Tutorials.Done("special-1");
                        checkBanners();
                    }
            ));

            return;
        }

        if (!Tutorials.IsFinished("special-2"))
        {
            Table node = (Table) slotsContent.getChildren().get(childOffset + 2);

            pushMenu(new AnchorTutorialMenu(
                node,
                "tutorial-hint-special-2", -78, 48,
                L.get("MENU_TUTORIAL_HINT_SPECIAL_2"),
                28, 190, 200, 48,
                () -> {
                    Tutorials.Done("special-2");
                    checkBanners();
                }
            ));

            return;
        }

        if (!Tutorials.IsFinished("fight"))
        {
            pushMenu(new AnchorTutorialMenu(
                quickPlay,
                "tutorial-hint-fight", -34, -48,
                L.get("MENU_TUTORIAL_HINT_FIGHT_TYPE"),
                28, 190, 200, 48,
                () -> {
                    Tutorials.Done("fight");
                    checkBanners();
                }
            ));

            return;
        }

        UserProfile userProfile = BrainOutClient.ClientController.getUserProfile();

        if (userProfile != null && userProfile.getStats().get(Constants.Stats.TIME_SPENT, 0.0f) > 5)
        {
            if (!Tutorials.IsFinished("visibility-1"))
            {
                pushMenu(new RichTutorialMenu(L.get("MENU_TUTORIAL_VIS_1"), () -> {
                    Tutorials.Done("visibility-1");
                    checkBanners();
                }));

                return;
            }

            if (!Tutorials.IsFinished("visibility-2"))
            {
                pushMenu(new RichTutorialMenu(L.get("MENU_TUTORIAL_VIS_2"), () -> {
                    Tutorials.Done("visibility-2");
                    checkBanners();
                }));

                return;
            }

            if (!Tutorials.IsFinished("visibility-3"))
            {
                pushMenu(new RichTutorialMenu(L.get("MENU_TUTORIAL_VIS_3"), () -> {
                    Tutorials.Done("visibility-3");
                    checkBanners();
                }));

                return;
            }
        }

        if (Greenlight.show())
        {
            return;
        }

        if (StoreBanner.show())
        {
            return;
        }
    }

    @Override
    public void onInit()
    {
        super.onInit();

        getRootActor().layout();

        checkBanners();
        initWidgets();
        checkFreePlay();
        setupWatcher();

    }

    private void setupWatcher()
    {
        Map.SetWatcher(new Watcher()
        {
            @Override
            public float getWatchX()
            {
                CSGame state = BrainOutClient.ClientController.getState(CSGame.class);

                if (state == null)
                    return 0;

                PlayerData playerData = state.getPlayerData();
                return playerData != null ? playerData.getX() : 0;
            }

            @Override
            public float getWatchY()
            {
                CSGame state = BrainOutClient.ClientController.getState(CSGame.class);

                if (state == null)
                    return 0;

                PlayerData playerData = state.getPlayerData();
                return playerData != null ? playerData.getY() : 0;
            }

            @Override
            public boolean allowZoom()
            {
                return false;
            }

            @Override
            public float getScale()
            {
                return 1.0f;
            }

            @Override
            public String getDimension()
            {
                CSGame state = BrainOutClient.ClientController.getState(CSGame.class);

                if (state == null)
                    return "default";

                PlayerData playerData = state.getPlayerData();

                if (playerData == null)
                    return "default";

                return playerData.getDimension();
            }
        });
    }

    private void checkFreePlay()
    {
        if (BrainOutClient.ConnectFreePlayPartyId != null)
        {
            Matchmaking.JoinFreePlay(BrainOutClient.ConnectFreePlayPartyId);
            BrainOutClient.ConnectFreePlayPartyId = null;
        }
    }

    @Override
    protected boolean shouldOpenSlotAtStart()
    {
        return false;
    }

    private void updateControlsInfo()
    {
        playersOnline = new Label("", BrainOutClient.Skin, "title-green");
        playersOnline.setAlignment(Align.center);

        TextButton base = new TextButton(
            L.get("MENU_HOME_BASE"),
            BrainOutClient.Skin, "button-default");

        globalConflict = new TextButton(
                L.get("MENU_GLOBAL_CONFLICT"),
                BrainOutClient.Skin, "button-activated");

        quickPlay = new TextButton(
            L.get("MENU_QUICK_PLAY"),
            BrainOutClient.Skin, "button-default");

        TextButton freePlay = new TextButton(
            L.get("MENU_FREE_PLAY"),
            BrainOutClient.Skin, "button-default");

        findGame = new TextButton(
            L.get("MENU_FIND_GAME"),
            BrainOutClient.Skin, "button-default");
        TextButton profile = new TextButton(
            L.get("MENU_CONNECT_ACCOUNT"),
            BrainOutClient.Skin, "button-default");

        base.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                goToBase();
            }
        });

        quickPlay.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                quickPlay();
            }
        });

        freePlay.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                freePlay();
            }
        });

        findGame.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                findGame();
            }
        });

        globalConflict.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                globalConflict();
            }
        });

        profile.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);

                openUserProfile();
            }
        });

        controls.add(playersOnline).colspan(3).expandX().pad(8).padTop(0).fillX().row();


        if (HomeHub.ENDPOINT != null)
        {
            if (HomeHub.OWNER && HomeHub.MATCH_RUNNING)
            {
                // the owner left a match that is still going on
                if (HomeHub.AWAY_FROM_MATCH) HubPanel.add(controls,"Вернуться в матч",HomeHub::rejoin);
                HubPanel.add(controls,"Завершить матч",() -> HomeHub.confirmEndMatch());
            }
            HubPanel.add(controls,"Свободная Зона",HomeHub::zone);
            HubPanel.add(controls,"LAN-подключение",()->pushMenu(new HubPanel(true)));
            HubPanel.add(controls,"Серверы Steam",()->pushMenu(new SteamHubMenu()));
            HubPanel.add(controls,"Запуск матча", () -> HomeHub.openMatch(this, () -> pushMenu(new HubPanel(false))));
            if (!HomeHub.OWNER) HubPanel.add(controls,"В свой хаб",()->HomeHub.changeHost("home"));
        }
        else
        {
        controls.add(globalConflict).colspan(3).expandX().height(32).fillX().row();
        controls.add(quickPlay).colspan(3).expandX().height(32).fillX().row();
        controls.add(freePlay).colspan(3).expandX().height(32).fillX().row();
        controls.add(findGame).colspan(3).expandX().height(32).fillX().row();
        controls.add(profile).colspan(3).expandX().height(32).fillX().row();
        }

        {
            {
                Button authors = new Button(BrainOutClient.Skin, "button-notext");

                {
                    Image img = new Image(BrainOutClient.Skin, "icon-authors");
                    img.setScaling(Scaling.none);
                    img.setTouchable(Touchable.disabled);
                    authors.add(img);
                }

                Tooltip.RegisterToolTip(authors, L.get("MENU_AUTHORS"), this);

                authors.addListener(new ClickOverListener()
                {
                    @Override
                    public void clicked(InputEvent event, float x, float y)
                    {
                        Menu.playSound(MenuSound.select);

                        pushMenu(new AuthorsMenu());
                    }
                });

                controls.add(authors).expandX().height(32).fillX();
            }

            {
                Button settings = new Button(BrainOutClient.Skin, "button-notext");

                {
                    Image img = new Image(BrainOutClient.Skin, "icon-settings");
                    img.setScaling(Scaling.none);
                    img.setTouchable(Touchable.disabled);
                    settings.add(img);
                }

                Tooltip.RegisterToolTip(settings, L.get("MENU_SETTINGS"), this);

                settings.addListener(new ClickOverListener()
                {
                    @Override
                    public void clicked(InputEvent event, float x, float y)
                    {
                        Menu.playSound(MenuSound.select);

                        pushMenu(new SettingsMenu());
                    }
                });

                controls.add(settings).expandX().height(32).fillX();
            }

            {
                Button exit = new Button(BrainOutClient.Skin, "button-red-border");

                {
                    Image img = new Image(BrainOutClient.Skin, "icon-exit");
                    img.setScaling(Scaling.none);
                    img.setTouchable(Touchable.disabled);
                    exit.add(img);
                }

                Tooltip.RegisterToolTip(exit, L.get("MENU_EXIT"), this);

                exit.addListener(new ClickOverListener()
                {
                    @Override
                    public void clicked(InputEvent event, float x, float y)
                    {
                        Menu.playSound(MenuSound.select);

                        showExitPrompt();
                    }
                });

                controls.add(exit).expandX().height(32).fillX().row();
            }
        }
    }

    private void showExitPrompt()
    {
        pushMenu(new ExitPopup());
    }

    private void setPlayerScale(float scale)
    {
        CSGame csGame = BrainOutClient.ClientController.getState(CSGame.class);

        if (csGame == null)
            return;

        PlayerData playerData = csGame.getPlayerData();

        if (playerData == null)
            return;

        ClientPlayerComponent cpc = playerData.getComponent(ClientPlayerComponent.class);

        if (cpc == null)
            return;

        cpc.setScale(scale);
    }

    public void goToBase()
    {
        GameState gs = getGameState();

        if (gs == null)
            return;

        pop();

        setPlayerScale(1.0f);

        Menu topMenu = gs.topMenu();

        if (topMenu instanceof ActionPhaseMenu)
        {
            ActionPhaseMenu aps = ((ActionPhaseMenu) topMenu);

            aps.overrideEscape(() -> gs.pushMenu(new LobbyMenu(getShopCart())));
        }

        CSGame csGame = BrainOutClient.ClientController.getState(CSGame.class);

        if (csGame != null)
        {
            PlayerData playerData = BrainOutClient.ClientController.getState(CSGame.class).getPlayerData();

            if (playerData != null)
            {
                ClientPlayerComponent cpc = playerData.getComponent(ClientPlayerComponent.class);

                if (cpc != null)
                {
                    Map.SetWatcher(cpc);
                }
            }
        }
    }

    private void freePlay()
    {
        pushMenu(new FreePlayQuestsMenu());
    }

    private void openUserProfile()
    {
        pushMenu(new PlayerProfileMenu()
        {
            @Override
            protected void receive(ProfileCallback callback)
            {
                Gdx.app.postRunnable(() ->
                    callback.received(true, BrainOutClient.ClientController.getUserProfile()));
            }

            @Override
            protected String getSteamID()
            {
                return null;
            }

            @Override
            protected String getAccountID()
            {
                return BrainOutClient.ClientController.getMyAccount();
            }

            @Override
            protected boolean hasComplaintsButton()
            {
                return false;
            }
        });
    }

    private void openUserProfileInBrowser()
    {
        LoginService loginService = LoginService.Get();

        LoginService.AccessToken token = loginService.getCurrentAccessToken();

        HashMap<String, String> args = new HashMap<>();
        args.put("access_token", token.get());

        Object www = EnvironmentService.Get().getEnvironmentVariables().get("www");

        if (www == null)
            return;

        BrainOutClient.Env.openURI(www.toString() +
            "/import?" + HttpParametersUtils.convertHttpParameters(args));
    }

    @Override
    public boolean escape()
    {
        goToBase();

        return true;
    }

    // revive: the chat keys (Y / U by default) open the hub chat too, not only the chat button
    @Override
    public boolean keyDown(int keyCode)
    {
        if (!(getKeyboardFocus() instanceof TextField))
        {
            com.desertkun.brainout.client.settings.KeyProperties.Keys action =
                BrainOutClient.ClientSett.getControls().getKey(keyCode);

            if (action == com.desertkun.brainout.client.settings.KeyProperties.Keys.chat ||
                action == com.desertkun.brainout.client.settings.KeyProperties.Keys.teamChat)
            {
                openLobbyChat();
                return true;
            }
        }

        return super.keyDown(keyCode);
    }

    private void globalConflict()
    {
        if (!BrainOut.OnlineEnabled())
        {
            BrainOutClient.getInstance().topState().pushMenu(new AlertPopup(
                    BrainOutClient.Env.getOfflineBuildError("Run Server Game Phase.bat")
            ));
            return;
        }

        RoomSettings roomSettings1 = new RoomSettings();
        roomSettings1.setRegion(BrainOutClient.ClientController.getMyRegion());

        pushMenu(new GlobalConflictMenu(new GlobalConflictMenu.Callback()
        {
            @Override
            public void selected(GameService.Room room)
            {
                Matchmaking.JoinRoom(room);
            }

            @Override
            public void cancelled()
            {
                //
            }

            @Override
            public void newOne(String zoneKey)
            {
                roomSettings1.setZone(zoneKey);

                find("main", roomSettings1, new Matchmaking.FindGameResult()
                {
                    @Override
                    public void success(String roomId)
                    {
                        //
                    }

                    @Override
                    public void failed(Request.Result status, Request request)
                    {
                        //
                    }

                    @Override
                    public void connectionFailed()
                    {

                    }
                }, true);
            }
        }, roomSettings1));
    }

    private void findGame()
    {
        if (!BrainOut.OnlineEnabled())
        {
            BrainOutClient.getInstance().topState().pushMenu(new AlertPopup(
                    BrainOutClient.Env.getOfflineBuildError("Run Server Game Phase.bat")
            ));
            return;
        }

        pushMenu(new ServerBrowserMenu(new ServerBrowserMenu.Callback()
        {
            @Override
            public void selected(GameService.Room room)
            {
                Matchmaking.JoinRoom(room);
            }

            @Override
            public void cancelled()
            {
                //
            }

            @Override
            public void newOne()
            {
                quickPlay();
            }
        }, roomSettings, ServerBrowserMenu.Mode.standard));
    }

    @Override
    protected void userProfileUpdated()
    {
        super.userProfileUpdated();

        updateRoomSettings();
    }

    @Override
    public void act(float delta)
    {
        super.act(delta);

        checkTimer -= delta;

        if (checkTimer < 0)
        {
            checkTimer = 20;

            updateGamesStatus();
        }
    }

    private void updateGamesStatus()
    {
        if (!BrainOut.OnlineEnabled())
            return;

        GameService gameService = GameService.Get();

        if (gameService != null)
        {
            gameService.getStatus(
                (service, request, result, status) ->
            {
                if (result == Request.Result.success)
                {
                    Gdx.app.postRunnable(() -> updatePlayersOnline(status.players));
                }
            });
        }
    }

    private void updatePlayersOnline(int amount)
    {
        roomSettings.setLevelGap(calculateLevelGap(amount));

        playersOnline.setText(
            L.get("MENU_PLAYERS_ONLINE", String.valueOf(amount))
        );
    }

    private int calculateLevelGap(int amount)
    {
        if (amount <= 80)
            return 100;

        if (amount <= 160)
            return 32;

        if (amount <= 320)
            return 16;

        return 8;
    }

    public void updateRoomSettings()
    {
        roomSettings.setLevel(BrainOutClient.ClientController.getUserProfile().getLevel(
            Constants.User.LEVEL
        ));
    }

    private void quickPlay()
    {
        if (!BrainOut.OnlineEnabled())
        {
            BrainOutClient.getInstance().topState().pushMenu(new AlertPopup(
                BrainOutClient.Env.getOfflineBuildError("Run Server Game Phase.bat")
            ));
            return;
        }

        pushMenu(new QuickPlayOptionsMenu(new QuickPlayOptionsMenu.Callback()
        {
            @Override
            public void selected(String name, RoomSettings settings, QuickPlayOptionsMenu menu)
            {
                find(name, settings, new Matchmaking.FindGameResult()
                {
                    @Override
                    public void success(String roomId)
                    {
                        //
                    }

                    @Override
                    public void failed(Request.Result status, Request request)
                    {
                        //
                    }

                    @Override
                    public void connectionFailed()
                    {

                    }
                }, name.equals("main") || name.equals("custom"));
            }

            @Override
            public void cancelled()
            {
                //
            }
        }, roomSettings));
    }

    private void find(String name, RoomSettings settings, Matchmaking.FindGameResult result,
                      boolean trackStarted)
    {
        BrainOutClient.ClientController.setState(new CSQuickPlay(name, settings, result, trackStarted));
    }

    @Override
    protected void updateSlotContents(Table custom, Table slotsContent, ButtonGroup<TextButton> buttonGroup)
    {
        super.updateSlotContents(custom, slotsContent, buttonGroup);

        Table buttons = new Table();
        buttons.align(Align.left);

        Table toolbar = new Table();
        toolbar.setName("hub-toolbar");
        toolbar.left().bottom();
        Table dummyButtons = new Table();
        dummyButtons.setName("hub-dummy-row");
        dummyButtons.left();
        toolbar.add(dummyButtons).height(64).padBottom(12).left().row();
        toolbar.add(buttons).height(64).left();
        custom.add(toolbar).padBottom(8).bottom().height(140).expandX().left();

        {
            Table buttonsGroup = new Table();
            buttons.add(buttonsGroup).size(64, 64).padLeft(8).left();

            {
                TextureRegion icon = BrainOutClient.getRegion("icon-chat");
                if (icon != null)
                {
                    chatButton = new TextButton("", BrainOutClient.Skin, "button-default");
                    chatButton.setName("hub-chat");
                    com.desertkun.brainout.menu.ui.Tooltip.RegisterToolTip(chatButton, "Чат", this);

                    Image image = new Image(icon);
                    image.setScaling(Scaling.none);
                    image.setFillParent(true);
                    image.setTouchable(Touchable.disabled);
                    chatButton.addActor(image);

                    chatButton.addListener(new ClickOverListener()
                    {
                        @Override
                        public void clicked(InputEvent event, float x, float y)
                        {
                            Menu.playSound(MenuSound.select);

                            openLobbyChat();
                        }
                    });

                    buttonsGroup.add(chatButton).size(64, 64).row();

                    chatBadge = new Image(BrainOutClient.Skin, "badge");
                    chatBadge.setScaling(Scaling.none);
                    chatBadge.setAlign(Align.left | Align.top);
                    chatBadge.setFillParent(true);
                    chatBadge.setTouchable(Touchable.disabled);
                    chatBadge.setVisible(false);

                    chatButton.addActor(chatBadge);
                }
            }
        }

        {
            TextureRegion icon = BrainOutClient.getRegion("icon-blog");
            if (icon != null)
            {
                TextButton blogButton = new TextButton("", BrainOutClient.Skin, "button-default");
                blogButton.setName("project-news");
                com.desertkun.brainout.menu.ui.Tooltip.RegisterToolTip(blogButton, "GitHub", this);
                blogButton.addListener(event -> {
                    if (event instanceof com.badlogic.gdx.scenes.scene2d.utils.ChangeListener.ChangeEvent)
                        event.cancel();
                    return false;
                });

                Image image = new Image(icon);
                image.setScaling(Scaling.none);
                image.setFillParent(true);
                image.setTouchable(Touchable.disabled);
                blogButton.addActor(image);

                blogButton.addListener(new ClickOverListener()
                {
                    @Override
                    public void clicked(InputEvent event, float x, float y)
                    {
                        Menu.playSound(MenuSound.select);

                        if (!openProjectGitHub())
                            pushMenu(new AlertPopup("Не удалось открыть GitHub в браузере."));
                    }
                });

                buttons.add(blogButton).expandY().bottom().size(64, 64).padLeft(12).left();

                // Dedicated upper row: the approved helmeted target icons (J / K).
                TextButton place = iconButton("icon-dummy-add", "Поставить манекен", () ->
                    BrainOutClient.ClientController.sendTCP(new com.desertkun.brainout.common.msg.client.TrainingDummyMsg(
                        com.desertkun.brainout.common.msg.client.TrainingDummyMsg.PLACE)));
                if (place != null) dummyButtons.add(place).size(64, 64).padLeft(8).left();
                TextButton remove = iconButton("icon-dummy-remove", "Убрать манекен", () ->
                    BrainOutClient.ClientController.sendTCP(new com.desertkun.brainout.common.msg.client.TrainingDummyMsg(
                        com.desertkun.brainout.common.msg.client.TrainingDummyMsg.REMOVE)));
                if (remove != null) dummyButtons.add(remove).size(64, 64).padLeft(12).left();
                if (System.getenv("BRAINOUT_HUB_NEXT") != null)
                {
                    updateButton = iconButton("icon-update", "Обновить игру", this::checkForGameUpdate);
                    if (updateButton != null)
                    {
                        showUpdateChecking(checkingUpdate);
                        buttons.add(updateButton).expandY().bottom().size(64, 64).padLeft(12).left();
                    }
                }

            }

        }
    }

    private static boolean openProjectGitHub()
    {
        String url = "https://github.com/markozph/brainout-redux";
        // DesktopLauncher intentionally enables headless AWT, so Desktop.browse is unavailable.
        if (System.getProperty("os.name", "").startsWith("Windows"))
        {
            try
            {
                String windows = System.getenv("SystemRoot");
                if (windows == null) windows = System.getenv("WINDIR");
                if (windows == null) throw new java.io.IOException("Windows directory unavailable");
                new ProcessBuilder(new java.io.File(windows, "explorer.exe").getAbsolutePath(), url).start();
                return true;
            }
            catch (java.io.IOException | SecurityException error)
            {
                Gdx.app.error("GitHub", "Cannot open project page with Windows", error);
            }
        }
        return Gdx.net.openURI(url);
    }

    private static boolean checkingUpdate;
    private TextButton updateButton;

    private final com.badlogic.gdx.utils.ObjectMap<String, com.badlogic.gdx.graphics.Texture> hubIcons =
        new com.badlogic.gdx.utils.ObjectMap<>();

    private com.badlogic.gdx.graphics.glutils.ShaderProgram hubGlowShader;

    private class HubIconImage extends Image
    {
        private final com.badlogic.gdx.graphics.Color glowColor;
        private final int glyphKind;
        HubIconImage(TextureRegion region, String name)
        {
            super(region);
            glyphKind = name.equals("icon-dummy-add") ? 0 : name.equals("icon-dummy-remove") ? 1 : 2;
            glowColor = name.equals("icon-dummy-add") ? new com.badlogic.gdx.graphics.Color(1f,.64f,.16f,1f) :
                name.equals("icon-dummy-remove") ? new com.badlogic.gdx.graphics.Color(1f,.25f,.2f,1f) :
                new com.badlogic.gdx.graphics.Color(.25f,.72f,1f,1f);
        }

        @Override
        public void draw(com.badlogic.gdx.graphics.g2d.Batch batch, float parentAlpha)
        {
            if (hubGlowShader == null)
            {
                String vertex = "attribute vec4 a_position; attribute vec4 a_color; attribute vec2 a_texCoord0; uniform mat4 u_projTrans; varying vec4 v_color; varying vec2 v_texCoords; void main(){v_color=a_color;v_color.a*=255.0/254.0;v_texCoords=a_texCoord0;gl_Position=u_projTrans*a_position;}";
                // Separate the crisp glyph from a broad Gaussian halo instead of brightening its edge.
                // Stock toolbar glyphs use 2x2 screen pixels; quantize only the glyph, not the soft halo.
                // Halo weights use the continuous fragment position, avoiding 2x2 blocks in the glow.
                // Exact grid geometry keeps the plus, cross and arrow symmetric.
                String fragment =
                    "#ifdef GL_ES\n" +
                    "precision mediump float;\n" +
                    "#endif\n" +
                    "varying vec4 v_color; varying vec2 v_texCoords;\n" +
                    "uniform sampler2D u_texture; uniform vec3 u_glow; uniform int u_kind;\n" +
                    "bool arrow(vec2 p){float dx=abs(p.x-14.0);return (dx<=2.0&&p.y>=6.0&&p.y<=12.0)||(p.y>=12.0&&p.y<=18.0&&dx<=18.0-p.y)||(dx<=6.0&&p.y==21.0);}\n" +
                    "vec4 glyph(vec2 uv){\n" +
                    " vec2 p=floor(uv*vec2(30.0,28.0));\n" +
                    " if(u_kind==2){\n" +
                    "  if(arrow(p))return vec4(1.0,1.0,.96,1.0);\n" +
                    "  if(arrow(p-vec2(-1.0,1.0)))return vec4(.56,.52,.65,1.0);\n" +
                    "  return vec4(0.0);\n" +
                    " }\n" +
                    " vec4 c=texture2D(u_texture,(p+vec2(.5))/vec2(30.0,28.0));\n" +
                    " vec2 d=abs(p-vec2(19.0,20.0));\n" +
                    " if(d.x<=3.0&&d.y<=3.0){\n" +
                    "  if(d.x==3.0&&d.y==3.0)return vec4(0.0);\n" +
                    "  bool mark=u_kind==0?((d.x==0.0&&d.y<=2.0)||(d.y==0.0&&d.x<=2.0)):(d.x==d.y&&d.x<=2.0);\n" +
                    "  return mark?vec4(1.0,1.0,.96,1.0):vec4(u_glow*.7,1.0);\n" +
                    " }\n" +
                    " return vec4(c.rgb,pow(c.a,12.0));\n" +
                    "}\n" +
                    "void main(){\n" +
                    " vec4 c=glyph(v_texCoords);float core=c.a;float halo=0.0;float weights=0.0;\n" +
                    " for(int x=-5;x<=5;x++){for(int y=-5;y<=5;y++){\n" +
                    "  vec2 d=vec2(float(x),float(y))+vec2(.5)-fract(v_texCoords*vec2(30.0,28.0));float w=exp(-dot(d,d)/12.5);\n" +
                    "  vec2 uv=v_texCoords+d*vec2(2.0/60.0,2.0/56.0);float a=0.0;\n" +
                    "  if(uv.x>=0.0&&uv.x<=1.0&&uv.y>=0.0&&uv.y<=1.0)a=glyph(uv).a;\n" +
                    "  halo+=a*w;weights+=w;\n" +
                    " }}\n" +
                    " halo=.7*halo/weights;float alpha=core+halo*(1.0-core);\n" +
                    " vec3 rgb=(c.rgb*core+u_glow*halo*(1.0-core))/max(alpha,.0001);\n" +
                    " gl_FragColor=v_color*vec4(rgb,alpha);\n" +
                    "}\n";
                hubGlowShader = new com.badlogic.gdx.graphics.glutils.ShaderProgram(vertex, fragment);
                if (!hubGlowShader.isCompiled()) throw new IllegalStateException(hubGlowShader.getLog());
            }
            com.badlogic.gdx.graphics.glutils.ShaderProgram previous = batch.getShader();
            batch.setShader(hubGlowShader);
            hubGlowShader.setUniformi("u_kind", glyphKind);
            hubGlowShader.setUniformf("u_glow",glowColor.r,glowColor.g,glowColor.b);
            try { super.draw(batch, parentAlpha); }
            finally { batch.setShader(previous); }
        }
    }

    private TextureRegion hubIcon(String name)
    {
        com.badlogic.gdx.graphics.Texture texture = hubIcons.get(name);
        if (texture == null)
        {
            texture = new com.badlogic.gdx.graphics.Texture(Gdx.files.classpath("hub-icons/" + name + ".png"));
            texture.setFilter(com.badlogic.gdx.graphics.Texture.TextureFilter.Nearest,
                com.badlogic.gdx.graphics.Texture.TextureFilter.Nearest);
            hubIcons.put(name, texture);
        }
        return new TextureRegion(texture);
    }

    @Override
    public void onRelease()
    {
        super.onRelease();
        for (com.badlogic.gdx.graphics.Texture texture : hubIcons.values()) texture.dispose();
        hubIcons.clear();
        if (hubGlowShader != null) { hubGlowShader.dispose(); hubGlowShader = null; }
    }

    /** A 64x64 hub button with an icon, like the chat / GitHub ones; the hint shows on hover. */
    private TextButton iconButton(String region, String hint, Runnable action)
    {
        TextureRegion icon = hubIcon(region);
        TextButton button = new TextButton("", BrainOutClient.Skin, "button-default");
        button.setName(region);
        // Assets include their glow padding and are drawn at native pixel size.
        Image image = new HubIconImage(icon, region);
        image.setScaling(Scaling.none);
        image.setFillParent(true);
        image.setTouchable(Touchable.disabled);
        button.addActor(image);
        button.addListener(new ClickOverListener()
        {
            @Override
            public void clicked(InputEvent event, float x, float y)
            {
                Menu.playSound(MenuSound.select);
                action.run();
            }
        });
        com.desertkun.brainout.menu.ui.Tooltip.RegisterToolTip(button, hint, this);
        return button;
    }

    private void showUpdateChecking(boolean checking)
    {
        if (updateButton == null) return;
        // the icon dims while the release is being checked
        for (com.badlogic.gdx.scenes.scene2d.Actor child : updateButton.getChildren())
            if (child instanceof Image) child.getColor().a = checking ? .35f : 1f;
    }

    // the update window and what the updater reported last: the window can be hidden and opened
    // again with the button while the download goes on
    private static com.desertkun.brainout.menu.popups.UpdateProgressPopup updatePopup;
    private static String updateStatus = "Проверяю обновления…";
    private static long updateDone = -1, updateTotal = -1;

    private void showUpdatePopup()
    {
        if (updatePopup != null && !updatePopup.isClosed()) return;
        updatePopup = new com.desertkun.brainout.menu.popups.UpdateProgressPopup();
        updatePopup.setStatus(updateStatus);
        updatePopup.setProgress(updateDone, updateTotal);
        pushMenu(updatePopup);
    }

    private static void closeUpdatePopup()
    {
        if (updatePopup != null && !updatePopup.isClosed()) updatePopup.pop();
        updatePopup = null;
    }

    private void checkForGameUpdate()
    {
        if (checkingUpdate)
        {
            showUpdatePopup();
            return;
        }
        checkingUpdate = true;
        updateStatus = "Проверяю обновления…";
        updateDone = updateTotal = -1;
        showUpdateChecking(true);
        showUpdatePopup();
        Thread worker = new Thread(() -> {
            try
            {
                Process process = new ProcessBuilder("../python/python.exe", "-u", "../support/release_update.py", "prepare")
                    .redirectErrorStream(true).start();
                String message = null;
                try (java.io.BufferedReader reader = new java.io.BufferedReader(
                    new java.io.InputStreamReader(process.getInputStream(), "UTF-8")))
                {
                    // "@stage <text>" and "@progress <done> <total>" lines (v0.13.2 updater) report
                    // the progress; the first other line is the result
                    String line;
                    while ((line = reader.readLine()) != null)
                    {
                        if (line.startsWith("@stage "))
                        {
                            String text = line.substring(7);
                            Gdx.app.postRunnable(() -> {
                                updateStatus = text;
                                if (updatePopup != null) updatePopup.setStatus(text);
                            });
                        }
                        else if (line.startsWith("@progress "))
                        {
                            String[] parts = line.split(" ");
                            try
                            {
                                long done = Long.parseLong(parts[1]), total = Long.parseLong(parts[2]);
                                Gdx.app.postRunnable(() -> {
                                    updateDone = done;
                                    updateTotal = total;
                                    if (updatePopup != null) updatePopup.setProgress(done, total);
                                });
                            }
                            catch (RuntimeException ignored) { }
                        }
                        else if (message == null && !line.trim().isEmpty())
                        {
                            message = line;
                        }
                    }
                }
                int status = process.waitFor();
                String result = message;
                Gdx.app.postRunnable(() -> {
                    checkingUpdate = false;
                    showUpdateChecking(false);
                    closeUpdatePopup();
                    if (status == 2)
                        pushMenu(new com.desertkun.brainout.menu.popups.ConfirmationPopup(result)
                        {
                            @Override public void yes() { HomeHub.installUpdate(); }
                        });
                    else pushMenu(new AlertPopup(result == null ? "Не удалось проверить обновления." : result));
                });
            }
            catch (Exception e)
            {
                Gdx.app.postRunnable(() -> {
                    checkingUpdate = false;
                    showUpdateChecking(false);
                    closeUpdatePopup();
                    pushMenu(new AlertPopup("Ошибка обновления: " + e.getMessage()));
                });
            }
        }, "release-update");
        worker.setDaemon(true);
        worker.start();
    }

    private void openLobbyChat()
    {
        ChatWidget.Open();
    }

    private void openWiki()
    {
        if (BrainOutClient.LocalizationMgr.getCurrentLanguage().equals("RU"))
        {
            BrainOutClient.Env.openURI("https://brainout.fandom.com/ru");
        }
        else
        {
            BrainOutClient.Env.openURI("https://brainout.fandom.com");
        }
    }

    @Override
    protected void setUpRightPanel(Table rightContent)
    {
        super.setUpRightPanel(rightContent);

        rightContent.add(controls).pad(8).padTop(4).width(192).expandX().fillX().right().top().row();
    }
}
