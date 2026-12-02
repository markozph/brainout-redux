package com.desertkun.brainout.data.components;

import com.badlogic.gdx.graphics.g2d.Batch;
import com.badlogic.gdx.scenes.scene2d.actions.Actions;
import com.badlogic.gdx.scenes.scene2d.actions.RepeatAction;
import com.badlogic.gdx.scenes.scene2d.ui.Image;
import com.badlogic.gdx.scenes.scene2d.ui.Table;
import com.badlogic.gdx.scenes.scene2d.ui.VerticalGroup;
import com.badlogic.gdx.utils.Align;
import com.badlogic.gdx.utils.Scaling;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.ClientConstants;
import com.desertkun.brainout.content.components.ActiveStatsComponent;
import com.desertkun.brainout.data.active.ActiveData;
import com.desertkun.brainout.data.components.base.Component;
import com.desertkun.brainout.data.interfaces.RenderContext;
import com.desertkun.brainout.events.Event;
import com.desertkun.brainout.events.SimpleEvent;

import com.desertkun.brainout.reflection.Reflect;
import com.desertkun.brainout.reflection.ReflectAlias;

@Reflect("ActiveStatsComponent")
@ReflectAlias("data.components.ActiveStatsComponentData")
public class ActiveStatsComponentData<T extends ActiveStatsComponent> extends Component<T>
{
    private final Table ui;
    private VerticalGroup icons;

    protected HealthComponentData health;
    protected final ActiveData activeData;

    private static com.badlogic.gdx.graphics.glutils.ShaderProgram dummyIconShader;

    protected boolean isTrainingDummy(com.desertkun.brainout.data.active.PlayerData player)
    {
        com.desertkun.brainout.client.RemoteClient remote=BrainOutClient.ClientController.getRemoteClients().get(player.getOwnerId());
        return BrainOutClient.ClientController.getGameMode() instanceof com.desertkun.brainout.mode.GameModeLobby &&
            remote!=null && remote.getInfoBoolean("training-dummy",false);
    }

    public class StatIcon extends Image
    {
        public boolean trainingDummy;

        @Override
        public void draw(Batch batch,float alpha)
        {
            if (activeData instanceof com.desertkun.brainout.data.active.PlayerData)
            {
                com.desertkun.brainout.data.active.PlayerData player = (com.desertkun.brainout.data.active.PlayerData)activeData;
                if (player.getOwnerId() != BrainOutClient.ClientController.getMyId() &&
                    !isTrainingDummy(player) && !isAlliedPlayer(player)) return;
            }
            if (!trainingDummy) { super.draw(batch,alpha); return; }
            if (dummyIconShader==null)
            {
                // Rotate the existing cyan/blue palette to yellow/amber, preserving
                // the original icon pixels, white border and alpha.
                String vertex="attribute vec4 a_position; attribute vec4 a_color; attribute vec2 a_texCoord0; uniform mat4 u_projTrans; varying vec4 v_color; varying vec2 v_texCoords; void main(){v_color=a_color;v_color.a*=255.0/254.0;v_texCoords=a_texCoord0;gl_Position=u_projTrans*a_position;}";
                String fragment="#ifdef GL_ES\nprecision mediump float;\n#endif\nvarying vec4 v_color; varying vec2 v_texCoords; uniform sampler2D u_texture; void main(){vec4 c=texture2D(u_texture,v_texCoords);gl_FragColor=v_color*vec4(c.b,c.g,c.r,c.a);}";
                dummyIconShader=new com.badlogic.gdx.graphics.glutils.ShaderProgram(vertex,fragment);
                if (!dummyIconShader.isCompiled()) throw new IllegalStateException(dummyIconShader.getLog());
            }
            com.badlogic.gdx.graphics.glutils.ShaderProgram previous=batch.getShader();
            batch.setShader(dummyIconShader);
            try { super.draw(batch,alpha); }
            finally { batch.setShader(previous); }
        }

        public StatIcon(String textureRegion)
        {
            super(BrainOutClient.getRegion(textureRegion));

            setScaling(Scaling.none);
            setScale(1.0f / ClientConstants.Graphics.RES_SIZE);
            setSize(1.0f, 1.0f);
        }

        @Override
        public float getPrefWidth()
        {
            return 1.0f;
        }

        @Override
        public float getPrefHeight()
        {
            return 1.0f;
        }

        public void flash()
        {
            addAction(Actions.repeat(RepeatAction.FOREVER, Actions.sequence(
                Actions.visible(true),
                Actions.delay(0.25f),
                Actions.visible(false),
                Actions.delay(0.25f)
            )));
        }
    }

    public ActiveStatsComponentData(ActiveData activeData, T activeStatsComponent)
    {
        super(activeData, activeStatsComponent);

        this.activeData = activeData;
        this.ui = new Table(BrainOutClient.Skin);

        ui.setRound(false);
        ui.setSize(ClientConstants.Menu.PlayerStats.WIDTH,
                ClientConstants.Menu.PlayerStats.HEIGHT);
        ui.align(Align.bottom);
    }

    protected void initUI(Table ui, float width, float height)
    {
    }

    @Override
    public void init()
    {
        super.init();

        this.health = getComponentObject().getComponent(HealthComponentData.class);

        initUI(ui, ClientConstants.Menu.PlayerStats.WIDTH,
                ClientConstants.Menu.PlayerStats.HEIGHT);
        updateTeam();

        BrainOutClient.EventMgr.subscribe(Event.ID.simple, this);
    }

    @Override
    public void release()
    {
        super.release();

        BrainOutClient.EventMgr.unsubscribe(Event.ID.simple, this);
    }

    @Override
    public boolean onEvent(Event event)
    {
        switch (event.getID())
        {
            case simple:
            {
                if (((SimpleEvent) event).getAction() == null)
                    return false;

                switch (((SimpleEvent) event).getAction())
                {
                    case teamUpdated:
                    {
                        updateTeam();

                        break;
                    }
                }

                break;
            }
        }

        return false;
    }

    protected void updateTeam()
    {
    }

    @Override
    public void update(float dt)
    {
        super.update(dt);

        ui.act(dt);
    }

    @Override
    public void render(Batch batch, RenderContext context)
    {
        super.render(batch, context);

        ui.setPosition(
            activeData.getX() - ui.getWidth() / 2.0f,
            activeData.getY() + 3f);
        ui.draw(batch, 1);
    }

    protected boolean isAlliedPlayer(com.desertkun.brainout.data.active.PlayerData player)
    {
        com.desertkun.brainout.client.ClientController controller = BrainOutClient.ClientController;
        com.desertkun.brainout.mode.GameMode mode = controller.getGameMode();
        com.desertkun.brainout.client.states.CSGame game = controller.getState(com.desertkun.brainout.client.states.CSGame.class);
        com.desertkun.brainout.data.active.PlayerData me = game == null ? null : game.getPlayerData();
        if (mode == null || me == null || player.getOwnerId() == controller.getMyId()) return false;
        // Free-for-all modes consider even identical team values hostile. Never treat
        // stale remote-client metadata (or a reused dummy ID) as an ally there.
        if (mode.isEnemies(me.getTeam(), player.getTeam())) return false;
        if (mode.getID() != com.desertkun.brainout.mode.GameMode.ID.free) return true;
        return controller.getRemoteClients().get(player.getOwnerId()) != null &&
            !mode.isEnemies(controller.getMyId(), player.getOwnerId()) &&
            !mode.isEnemiesActive(me, player);
    }

    // Draw only identity widgets outside the world stencil; bodies and combat UI stay clipped.
    protected void renderIdentity(Batch batch, com.badlogic.gdx.scenes.scene2d.Actor... actors)
    {
        boolean clipped = com.badlogic.gdx.Gdx.gl.glIsEnabled(com.badlogic.gdx.graphics.GL20.GL_STENCIL_TEST);
        batch.flush();
        com.badlogic.gdx.Gdx.gl.glDisable(com.badlogic.gdx.graphics.GL20.GL_STENCIL_TEST);
        try
        {
            for (com.badlogic.gdx.scenes.scene2d.Actor actor : actors)
            {
                if (actor == null || !actor.isVisible() || actor.getParent() == null) continue;
                float x = actor.getX(), y = actor.getY();
                com.badlogic.gdx.math.Vector2 position = actor.getParent().localToStageCoordinates(
                    new com.badlogic.gdx.math.Vector2(x, y));
                actor.setPosition(position.x, position.y);
                try { actor.draw(batch, 1); }
                finally { actor.setPosition(x, y); }
            }
        }
        finally
        {
            batch.flush();
            if (clipped) com.badlogic.gdx.Gdx.gl.glEnable(com.badlogic.gdx.graphics.GL20.GL_STENCIL_TEST);
        }
    }

    public float getHealthValue()
    {
        return health.getHealth() / health.getInitHealth();
    }

    @Override
    public boolean hasRender()
    {
        return true;
    }

    @Override
    public boolean hasUpdate()
    {
        return true;
    }

    public Table getUi()
    {
        return ui;
    }

    protected void initStats()
    {
        this.icons = new VerticalGroup();
        icons.center();
        icons.setRound(false);
        icons.reverse(true);

        getUi().add(icons).width(4.0f).expandY().fillY().right().row(); //TODO: figure out why right alignment aligns to the center
    }

    public void removeIcon(StatIcon icon)
    {
        if (icons == null) return;
        icons.removeActor(icon);
    }

    public StatIcon addIcon(String textureRegion)
    {
        if (icons == null) return null;

        StatIcon icon = new StatIcon(textureRegion);
        icons.addActor(icon);
        return icon;
    }
}
