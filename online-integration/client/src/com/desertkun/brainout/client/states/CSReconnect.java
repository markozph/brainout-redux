package com.desertkun.brainout.client.states;

import com.badlogic.gdx.Gdx;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.Constants;
import com.desertkun.brainout.L;
import com.desertkun.brainout.client.ClientController;
import com.desertkun.brainout.online.NetworkClient;

import java.util.TimerTask;

public class CSReconnect extends ControllerState
{
    private float timer;
    private boolean active;

    @Override
    public ID getID()
    {
        return ID.reconnect;
    }

    @Override
    public void init()
    {
        timer = Constants.Connection.RECONNECT_TIME_OUT;
        active = true;

        tryConnect();
    }

    private void tryConnect()
    {
        BrainOutClient.Timer.schedule(new TimerTask()
        {
            @Override
            public void run()
            {
                Gdx.app.postRunnable(() -> doConnect());
            }
        }, 1000);
    }

    private void doConnect()
    {
        if(!active || getController().getState()!=this || com.desertkun.brainout.menu.impl.HomeHub.isChangingHub())return;
        ClientController C = BrainOutClient.ClientController;

        BrainOutClient.Network.connect(
            com.desertkun.brainout.menu.impl.HomeHub.STEAM ? 15000 : Constants.Connection.TIME_OUT,
            C.getServerLocation(),
            C.getServerTcpPort(),
            C.getServerUdpPort(), new NetworkClient.ConnectListener()
            {
                @Override
                public void success()
                {
                    connected();
                }

                @Override
                public void failed()
                {
                    if(!active || getController().getState()!=CSReconnect.this)return;
                    if (timer > 0)
                    {
                        tryConnect();
                    }
                    else
                    {
                        switchTo(new CSError(L.get("MENU_CONNECTION_ERROR")));
                    }
                }
            }
        );
    }

    private void connected()
    {
        if(!active || getController().getState()!=this)return;
        ClientController C = BrainOutClient.ClientController;

        switchTo(new CSConnected(C.getKey(), C.getMyId()));
    }

    @Override
    public void update(float dt)
    {
        super.update(dt);

        timer -= dt;
    }

    @Override
    public void release()
    {
        active=false;
    }
}
