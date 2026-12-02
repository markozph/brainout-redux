import com.badlogic.gdx.math.Vector2;
import com.desertkun.brainout.*;
import com.desertkun.brainout.client.states.*;
import com.desertkun.brainout.data.*;
import com.desertkun.brainout.data.active.*;
import com.desertkun.brainout.data.block.*;
import com.desertkun.brainout.data.components.*;

/** Local lab only: edits are restored in finally and never sent to the server. */
public final class ActionFixChecks {
    static void require(boolean value,String message){if(!value)throw new AssertionError(message);}
    static void run(CSGame game)throws Exception {
        PlayerData player=game.getPlayerData();ClientMap map=(ClientMap)player.getMap();
        float px=player.getX(),py=player.getY();
        int ox=10,oy=10;int[] layers={Constants.Layers.BLOCK_LAYER_FOREGROUND,Constants.Layers.BLOCK_LAYER_UPPER};
        BlockData solid=null;
        for(int x=0;x<map.getWidth()&&solid==null;x++)for(int y=0;y<map.getHeight();y++){
            BlockData b=map.getBlockAt(x,y,layers[0]);if(WorldVisibility.isSolidSurface(b)&&!b.getCreator().isCanBeSeenTrough()){solid=b;break;}
        }
        require(solid!=null,"Test wall missing");
        BlockData[][][] saved=new BlockData[2][24][18];
        PlayerData target=new PlayerData((com.desertkun.brainout.content.active.Player)player.getCreator(),player.getDimension());
        target.setId(-90321);target.setOwnerId(-90321);target.setTeam(player.getTeam());target.setX(ox+10);target.setY(oy+8);
        target.getComponentWithSubclass(SimplePhysicsComponentData.class).getHalfSize().set(.5f,1);
        java.lang.reflect.Field alive=ActiveData.class.getDeclaredField("alive");alive.setAccessible(true);alive.set(target,true);
        for(int l=0;l<2;l++)for(int x=0;x<24;x++)for(int y=0;y<18;y++){
            saved[l][x][y]=map.getBlockAt(ox+x,oy+y,layers[l]);map.setBlockNoRefresh(ox+x,oy+y,null,layers[l],false);
        }
        map.getActives().addItem(target.getId(),target);
        try {
            AimCursorCollision collision=new AimCursorCollision();Vector2 cursor=new Vector2();
            collision.move(map,player,ox+7,oy+8,ox+13,oy+8,cursor,false,true);
            require(cursor.x<ox+9.6f,"Initial ADS did not catch character");
            collision.move(map,player,cursor.x,cursor.y,ox+13,oy+8,cursor,true,false);
            require(cursor.x>ox+12.99f,"Held ADS still blocks on character");
            map.getActives().removeItem(target.getId());
            for(String side:new String[]{"left","right"}) {
                com.desertkun.brainout.content.block.Block open=BrainOut.ContentMgr.get("target-"+side,com.desertkun.brainout.content.block.Block.class);
                map.setBlockNoRefresh(ox+10,oy+8,open.getBlock(),layers[0],false);
                collision.move(map,player,ox+7,oy+8.5f,ox+13,oy+8.5f,cursor,false,true);
                require(cursor.x<ox+10,"Initial ADS did not catch range panel");
                collision.move(map,player,cursor.x,cursor.y,ox+13,oy+8.5f,cursor,true,false);
                require(cursor.x>ox+12.99f,"Held ADS still blocks on range panel");
            }
            map.setBlockNoRefresh(ox+10,oy+8,null,layers[0],false);
            for(int y=0;y<18;y++)map.setBlockNoRefresh(ox+10,oy+y,solid,layers[0],false);
            player.setX(ox+5);player.setY(oy+6);
            cursor.set(ox+17,oy+8);require(map.visibilityMask.clampAim(player,cursor),"Hidden ADS mark not recovered");
            require(cursor.x<ox+10,"ADS mark remained behind wall");
            collision.move(map,player,ox+7,oy+8,ox+15,oy+9,cursor,true,false);
            require(cursor.x<ox+10,"Held ADS passed through wall");
            player.setX(ox+15);cursor.set(ox+8,oy+8);
            require(map.visibilityMask.clampAim(player,cursor)&&cursor.x>ox+10.9f,"Moving field of view left mark on wrong side");
            Vector2 stable=new Vector2(cursor);map.visibilityMask.clampAim(player,cursor);
            require(cursor.epsilonEquals(stable,.001f),"Visible ADS recovery is unstable");
            java.lang.reflect.Method ally=ActiveStatsComponentData.class.getDeclaredMethod("isAlliedPlayer",PlayerData.class);ally.setAccessible(true);
            Object stats=player.getComponentWithSubclass(ActiveStatsComponentData.class);
            require((Boolean)ally.invoke(stats,target),"Team ally depends on missing/stale remote descriptor");
            System.out.println("ADS_INITIAL_CONTACT_HELD_ENTITY_PASS_WALL_FOV_RECOVERY_ALLY_PASS");
        } finally {
            map.getActives().removeItem(target.getId());player.setX(px);player.setY(py);
            for(int l=0;l<2;l++)for(int x=0;x<24;x++)for(int y=0;y<18;y++)map.setBlockNoRefresh(ox+x,oy+y,saved[l][x][y],layers[l],false);
        }
        Object current=BrainOutClient.ClientController.getState();CSReconnect stale=new CSReconnect();stale.init();stale.release();
        java.lang.reflect.Method connected=CSReconnect.class.getDeclaredMethod("connected");connected.setAccessible(true);connected.invoke(stale);
        require(BrainOutClient.ClientController.getState()==current,"Released reconnect callback stole new state");
        System.out.println("STALE_RECONNECT_CALLBACK_CANCELLED_PASS");
    }
}
