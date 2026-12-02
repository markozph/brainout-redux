package com.desertkun.brainout.components.my;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.graphics.g2d.Batch;
import com.badlogic.gdx.graphics.g2d.Batch;
import com.badlogic.gdx.math.MathUtils;
import com.badlogic.gdx.math.Vector2;
import com.badlogic.gdx.utils.Array;
import com.desertkun.brainout.BrainOut;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.ClientConstants;
import com.desertkun.brainout.Constants;
import com.desertkun.brainout.common.msg.client.*;
import com.desertkun.brainout.components.ClientPlayerComponent;
import com.desertkun.brainout.components.PlayerOwnerComponent;
import com.desertkun.brainout.components.WeaponSlotComponent;
import com.desertkun.brainout.content.Content;
import com.desertkun.brainout.content.active.Player;
import com.desertkun.brainout.content.bullet.Bullet;
import com.desertkun.brainout.content.components.InstrumentAimComponent;
import com.desertkun.brainout.content.consumable.ConsumableContent;
import com.desertkun.brainout.content.consumable.impl.InstrumentConsumableItem;
import com.desertkun.brainout.content.effect.SoundEffect;
import com.desertkun.brainout.content.instrument.Instrument;
import com.desertkun.brainout.content.instrument.Weapon;
import com.desertkun.brainout.content.shop.Slot;
import com.desertkun.brainout.data.ClientMap;
import com.desertkun.brainout.data.Map;
import com.desertkun.brainout.data.active.ActiveData;
import com.desertkun.brainout.data.active.FlyingTextData;
import com.desertkun.brainout.data.active.PlayerData;
import com.desertkun.brainout.data.components.*;
import com.desertkun.brainout.data.consumable.ConsumableContainer;
import com.desertkun.brainout.data.consumable.ConsumableRecord;
import com.desertkun.brainout.data.containers.ChunkData;
import com.desertkun.brainout.data.effect.DamageEffectData;
import com.desertkun.brainout.data.instrument.*;
import com.desertkun.brainout.data.interfaces.PointLaunchData;
import com.desertkun.brainout.data.interfaces.RenderContext;
import com.desertkun.brainout.events.*;
import com.desertkun.brainout.graphics.CenterSprite;
import com.desertkun.brainout.mode.ClientRealization;
import com.desertkun.brainout.mode.GameMode;
import com.desertkun.brainout.mode.GameModeRealization;

import java.util.Comparator;

public class MyPlayerComponent extends PlayerControllerComponentData
{
    private Vector2 screenCenter, prevWatchPos;

    private float hitTimer, watchUpdateTimer, updateDirectionTimer;
    private float prevHealth;
    private int posX, posY;

    private int currentSlot, previousSlot;
    private String currentMode, previousMode;
    private CenterSprite hitSprite;


    private CenterSprite hitSpriteBody;
    private CenterSprite hitSpriteHead;
    private boolean controller;

    public MyPlayerComponent(final PlayerData playerData)
    {
        super(playerData, null);

        hitTimer = 0;
        watchUpdateTimer = 0;
        screenCenter = new Vector2();
        prevWatchPos = new Vector2();
        previousSlot = -1;
        currentSlot = 0;
        currentMode = Constants.Properties.SLOT_PRIMARY;
        previousMode = null;
    }

    @Override
    protected void sendAim(boolean aim)
    {
        BrainOutClient.ClientController.sendUDP(new PlayerAimMsg(aim));

        BrainOut.EventMgr.sendEvent(PlayerAimEvent.obtain(aim));
    }

    @Override
    protected boolean weaponBusyForSprint()
    {
        InstrumentData held = getPlayerData().getCurrentInstrument();
        if (held == null) return false;
        MyWeaponComponent mwc = held.getComponent(MyWeaponComponent.class);
        WeaponSlotComponent slot = mwc != null ? mwc.getCurrentSlot() : null;
        if (slot == null) return false;
        if (slot.isReloadingOrChambering()) return true;
        // a knife swing doesn't end the sprint, a shot does
        Instrument instrument = held.getInstrument();
        boolean melee = instrument.getSlot() != null && "slot-melee".equals(instrument.getSlot().getID());
        return slot.isLaunching() && !melee;
    }

    @Override
    protected void sendState(Player.State state)
    {
        BrainOutClient.ClientController.sendTCP(new PlayerStateMsg(state));
    }

    @Override
    protected void sendPlayerData(boolean spectatorsOnly, int priority)
    {
        PlayerData playerData = getPlayerData();

        PlayerComponentData pcd = playerData.getComponent(ClientPlayerComponent.class);

        BrainOutClient.ClientController.sendUDP(new PlayerMoveMsg(
            playerData.getX(),
            playerData.getY(),
            getOriginalDirection(),
            pcd.getMousePosition().x, pcd.getMousePosition().y));
    }

    @Override
    protected void updateMoveDirection()
    {
        super.updateMoveDirection();

        //this.getMoveDirection().scl(1.5f);
    }

    private void updatePlayerData()
    {
        BrainOut.EventMgr.sendDelayedEvent(MyPlayerSetEvent.obtain(getPlayerData()));
    }

    @Override
    public boolean onEvent(Event event)
    {
        switch (event.getID())
        {
            case componentUpdated:
            {
                ComponentUpdatedEvent ev = ((ComponentUpdatedEvent) event);

                if (ev.component instanceof PlayerBoostersComponentData)
                {
                    BrainOutClient.EventMgr.sendDelayedEvent(
                        SimpleEvent.obtain(SimpleEvent.Action.playerInfoUpdated));
                }

                break;
            }
            case consumable:
            {
                PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

                if (poc == null)
                    return false;

                ConsumableEvent consumableEvent = ((ConsumableEvent) event);
                ConsumableRecord record = consumableEvent.record;

                switch (consumableEvent.action)
                {
                    case added:
                    {
                        initRecord(record);

                        if (poc.getCurrentInstrument() == null && record.getItem() instanceof InstrumentConsumableItem)
                        {
                            switchInstrument(record, null);
                        }

                        break;
                    }

                    case removed:
                    {
                        if (record == poc.getCurrentInstrumentRecord())
                        {
                            switchInstrument(null, null);
                        }

                        break;
                    }
                }

                break;
            }

            case selectPreviousSlot:
            {
                if (currentSlot >= 0 && previousSlot >= 0)
                {
                    if (selectSlot(previousSlot, previousMode))
                    {
                        int tmp = previousSlot;
                        previousSlot = currentSlot;
                        currentSlot = tmp;

                        String tmp2 = previousMode;
                        previousMode = currentMode;
                        currentMode = tmp2;
                    }
                }

                break;
            }

            case selectSlot:
            {
                SelectSlotEvent e = ((SelectSlotEvent) event);

                if (selectSlot(e.slot, e.mode))
                {
                    previousSlot = currentSlot;
                    currentSlot = e.slot;

                    previousMode = currentMode;
                    currentMode = e.mode;

                    return true;
                }

                break;
            }

            case gameController:
            {
                GameControllerEvent gcEvent = (GameControllerEvent) event;

                switch (gcEvent.action)
                {
                    case switchWeapon:
                    {
                        switchInstrument();
                        updatePlayerData();

                        break;
                    }

                    case move:
                    {
                        setMoveDirection(gcEvent.data);

                        break;
                    }

                    case aim:
                    {
                        controller = gcEvent.flag;
                        setAimDirection(gcEvent.data, false);

                        break;
                    }

                    case absoluteAim:
                    {
                        setAimDirection(gcEvent.data, true);

                        break;
                    }

                    case dropInstrument:
                    {
                        dropInstrument();

                        break;
                    }

                    case dropAmmo:
                    {
                        dropAmmo();

                        break;
                    }

                    case quickMelee:
                        quickMelee();
                        return true;
                    case beginSit:
                    {
                        setPositionMode(state == Player.State.sit ? PositionMode.normal : PositionMode.sit);
                        return true;
                    }
                    case squat:
                    {
                        setPositionMode(state == Player.State.crawl ? PositionMode.normal : PositionMode.crouch);
                        return true;
                    }
                    case endSit:
                    {
                        return true;
                    }
                    case beginRun:
                    {
                        setRun(true);
                        return true;
                    }
                    case endRun:
                    {
                        setRun(false);
                        return true;
                    }

                    case switchZoom:
                    {
                        switchZoom();

                        return true;
                    }

                    case activate:
                    {
                        if (activate())
                        {
                            return true;
                        }

                        InstrumentData currentInstrument = getPlayerData().getCurrentInstrument();
                        if (currentInstrument != null)
                        {
                            if (currentInstrument.onEvent(event))
                            {
                                return true;
                            }
                        }
                    }
                }

                break;
            }

            case hitConfirmed:
            {
                HitConfirmEvent e = ((HitConfirmEvent) event);

                Map hitMap = e.d >= 0 ? Map.Get(Map.FindDimension(e.d)) : null;
                hitTarget = hitMap != null ? hitMap.getActiveData(e.obj) : null;
                showHitMarker(e.collider, e.x, e.y, e.dmg, e.d);
                hitTarget = null;

                break;
            }

            case damaged:
            {
                DamagedEvent damaged = (DamagedEvent) event;

                // someone hit us
                if (damaged.data == getPlayerData())
                {
                    showDamageMarker(damaged.x, damaged.y, damaged.angle);

                    if (damaged.content instanceof Bullet)
                    {
                        Bullet bullet = ((Bullet) damaged.content);

                        ClientMap map = ((ClientMap) getMap());

                        if (map != null)
                            map.shake(bullet.getHitShake());
                    }

                    updatePlayerData();
                }

                break;
            }

            case ammoLoaded:
            {
                PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

                ConsumableContainer container = poc.getConsumableContainer();

                AmmoLoadedEvent ale = ((AmmoLoadedEvent) event);

                ConsumableRecord bullets = container.get(ale.bulletsId);

                if (bullets != null && bullets.getItem().getContent() instanceof Bullet) {

                    if (bullets.getAmount() - ale.ammoCount > 0)
                    {
                        bullets.setAmount(bullets.getAmount() - ale.ammoCount);
                    }
                    else if (bullets.getAmount() - ale.ammoCount <= 0)
                    {
                        container.removeRecord(bullets);
                    }

                    container.updateWeight();

                    BrainOut.EventMgr.sendDelayedEvent(SimpleEvent.obtain(SimpleEvent.Action.consumablesUpdated));
                }

                break;
            }
        }

        return false;
    }

    private ClientActiveActivatorComponentData getClosestActivator()
    {
        PlayerData playerData = getPlayerData();
        if (playerData == null)
            return null;

        Map map = getMap();

        if (map == null)
            return null;

        ActiveData closestActive = map.getClosestActive(16,
            getPlayerData().getX(), getPlayerData().getY(),
            ActiveData.class, activeData ->
        {
            if (activeData == playerData)
                return false;

            ClientActiveActivatorComponentData aa =
                    activeData.getComponentWithSubclass(ClientActiveActivatorComponentData.class);
            if (aa == null)
                return false;

            return aa.test(playerData);
        });

        if (closestActive == null)
            return null;

        return closestActive.getComponentWithSubclass(ClientActiveActivatorComponentData.class);
    }

    private boolean activateClosestActive()
    {
        ClientActiveActivatorComponentData activator = getClosestActivator();

        return activator != null && activator.activate(getPlayerData());
    }

    private boolean activate()
    {
        ActiveProgressVisualComponentData pvc = getPlayerData().getComponent(ActiveProgressVisualComponentData.class);

        if (pvc != null)
        {
            if (pvc.isActive() && pvc.isCancellable())
            {
                BrainOutClient.ClientController.sendTCP(new CancelPlayerProgressMsg());
                return true;
            }
        }

        return activateClosestActive();
    }

    private int quickReturnId, quickKnifeId;
    private ConsumableRecord meleeAfterReload;
    private String returnMode;
    private WeaponSlotComponent swingSlot;
    private int swingSequence;
    private boolean swingPoseSeen;
    private float pendingTime, recoveryTime;

    private void quickMelee()
    {
        if (swingSlot != null || getPlayerData().isWounded() || !isEnabled()) return;
        PlayerOwnerComponent owner = getPlayerData().getComponent(PlayerOwnerComponent.class);
        if (owner == null) return;
        ConsumableRecord previous = owner.getCurrentInstrumentRecord();
        Slot melee = BrainOutClient.ContentMgr.get("slot-melee", Slot.class);
        ConsumableRecord knife = owner.getNextInstrumentForSlot(melee, null);
        if (previous == null || knife == null) return;

        MyWeaponComponent previousWeapon = owner.getCurrentInstrument().getComponent(MyWeaponComponent.class);
        if (previousWeapon != null && previousWeapon.isHandlingReload())
        {
            meleeAfterReload = previous;
            return;
        }
        returnMode = previousWeapon != null && previousWeapon.getCurrentSlot() != null
            ? previousWeapon.getCurrentSlot().getSlot() : currentMode;
        if (previous != knife) selectRecord(knife, Constants.Properties.SLOT_PRIMARY);
        if (owner.getCurrentInstrumentRecord() != knife) return;
        MyWeaponComponent weapon = owner.getCurrentInstrument().getComponent(MyWeaponComponent.class);
        if (weapon == null || weapon.getCurrentSlot() == null)
        {
            if (previous != knife) selectRecord(previous, returnMode);
            return;
        }

        quickReturnId = previous.getId();
        quickKnifeId = knife.getId();
        pendingTime = recoveryTime = 0;
        swingSlot = weapon.getCurrentSlot();
        swingSequence = swingSlot.getShootSequence();
        swingPoseSeen = false;
        swingSlot.beginSingleSwing();
        if (!swingSlot.isSingleSwingPending()) finishQuickMelee(owner);
    }

    private void finishQuickMelee(PlayerOwnerComponent owner)
    {
        swingSlot.endSingleSwing();
        swingSlot = null;
        if (owner == null || owner.getCurrentInstrumentRecord() == null ||
            owner.getCurrentInstrumentRecord().getId() != quickKnifeId || quickReturnId == quickKnifeId) return;
        // the quick-strike key still held after the hit: the melee weapon stays in the hands
        int key = BrainOutClient.ClientSett.getControls().getKeyCode(
            com.desertkun.brainout.client.settings.KeyProperties.Keys.slotKnifeAlt, com.badlogic.gdx.Input.Keys.V);
        if (com.badlogic.gdx.Gdx.input.isKeyPressed(key)) return;

        ConsumableRecord previous = owner.getConsumableContainer().get(quickReturnId);
        if (previous != null) selectRecord(previous, returnMode);
    }

    private void updateQuickMelee(float dt)
    {
        PlayerOwnerComponent owner = getPlayerData().getComponent(PlayerOwnerComponent.class);
        if (meleeAfterReload != null)
        {
            boolean stillEquipped = owner != null && owner.getCurrentInstrumentRecord() == meleeAfterReload;
            meleeAfterReload = null;
            if (stillEquipped) quickMelee();
        }
        if (swingSlot == null) return;
        if (owner != null && owner.getCurrentInstrumentRecord() != null &&
            owner.getCurrentInstrumentRecord().getId() == quickKnifeId && !getPlayerData().isWounded())
        {
            if (swingSlot.isSingleSwingPending())
            {
                pendingTime += dt;
                if (pendingTime < 2.5f) return;
            }
            else
            {
                recoveryTime += dt;
                // The hit reaches the animation controller through queued events.
                PlayerComponentData player = getPlayerData().getComponent(ClientPlayerComponent.class);
                if (player != null && swingSlot.getShootSequence() != swingSequence)
                {
                    if (!swingPoseSeen && recoveryTime >= 0.05f) player.ensureQuickHitPose();
                    if (player.isPlayingHitAnimation()) { swingPoseSeen = true; return; }
                }
                if (recoveryTime < 0.15f) return;
            }
        }
        finishQuickMelee(owner);
    }

    private boolean selectSlot(int slot, String mode)
    {
        if (getPlayerData().isWounded())
            return false;

        if (!isEnabled())
            return false;

        if (slot >= ClientConstants.Inventory.SLOTS.size)
            return false;

        String slotName = ClientConstants.Inventory.SLOTS.get(slot);
        Slot slotContent = ((Slot) BrainOutClient.ContentMgr.get(slotName));

        if (slotContent == null)
            return false;

        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        if (poc == null)
            return false;

        if (poc.getCurrentInstrumentRecord() == null)
            return false;

        PlayerComponentData pc = getPlayerData().getComponent(PlayerComponentData.class);
        if (pc != null && pc.isPlayingCustomAnimation())
        {
            return false;
        }

        ConsumableRecord current = poc.getCurrentInstrumentRecord();
        ConsumableRecord next = poc.getNextInstrumentForSlot(slotContent, current);

        if (current != null && current == next)
        {
            if (currentMode != null && currentMode.equals(mode))
                return false;

            if (current.getItem() instanceof InstrumentConsumableItem)
            {
                InstrumentData instrumentData = ((InstrumentConsumableItem) current.getItem()).getInstrumentData();
                MyWeaponComponent mwc = instrumentData.getComponent(MyWeaponComponent.class);
                if (mwc != null && mwc.getSlots() != null && mode != null)
                {
                    if (!mwc.getSlots().containsKey(mode))
                        return false;
                }
            }
        }

        return next != null && selectRecord(next, mode);
    }

    public boolean selectRecord(ConsumableRecord record, String mode)
    {
        boolean result = true;

        if (record.getItem() instanceof InstrumentConsumableItem)
        {
            InstrumentConsumableItem item = ((InstrumentConsumableItem) record.getItem());

            ConsumableContent.SelectKind selectKind = item.getContent().getSelectKind();

            switch (selectKind)
            {
                case selectable:
                {
                    switchInstrument(record, mode);
                    updatePlayerData();

                    result = true;
                    break;
                }
                case canBeActivated:
                {
                    BrainOut.EventMgr.sendDelayedEvent(item.getInstrumentData(),
                            ActivateInstrumentEvent.obtain(record));

                    result = false;
                    break;
                }
                case disabled:
                {
                    // ignore
                    result = false;
                    break;
                }
            }
        }

        updateMoveDirection();

        return result;
    }

    private void switchZoom()
    {
        ClientPlayerComponent cpc = getPlayerData().getComponent(ClientPlayerComponent.class);

        if (cpc.getScale() == 1.0f)
            cpc.setScale(0.75f);
        else if (cpc.getScale() == 0.75f)
            cpc.setScale(0.5f);
        else cpc.setScale(1.0f);
    }

    private void initRecord(ConsumableRecord record)
    {
        if (record.getItem() instanceof InstrumentConsumableItem)
        {
            initInstrument(((InstrumentConsumableItem) record.getItem()).getInstrumentData(), record);
        }
    }

    private boolean dropAmmo()
    {
        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        if (poc == null)
            return false;

        if (poc.getCurrentInstrument() != null)
        {
            InstrumentData instrumentData = poc.getCurrentInstrument();
            if (instrumentData instanceof WeaponData)
            {
                WeaponData weaponData = ((WeaponData) instrumentData);
                MyWeaponComponent myWeaponComponent = weaponData.getComponent(MyWeaponComponent.class);
                if (myWeaponComponent != null)
                {
                    WeaponSlotComponent slot = myWeaponComponent.getCurrentSlot();

                    if (slot == null || slot.getBullet() == null)
                        return false;

                    if (slot.getBullet().isDropable())
                    {
                        ConsumableRecord record = poc.getConsumableContainer().getConsumable(slot.getBullet());

                        if (record != null)
                        {
                            return dropItem(record, slot.getBullet().getDropAtOnce(),
                                    getPlayerData().getAngle());
                        }
                    }
                }
            }
        }

        return false;
    }

    private boolean dropInstrument()
    {
        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        if (poc == null)
            return false;

        if (poc.getCurrentInstrument() != null)
        {
            return dropItem(poc.getCurrentInstrumentRecord(), 1,
                    getPlayerData().getAngle());
        }

        return false;
    }

    private void setAimDirection(Vector2 mousePos, boolean absolute)
    {
        PlayerData playerData = getPlayerData();

        ClientPlayerComponent pcd = playerData.getComponent(ClientPlayerComponent.class);

        Vector2 pointPos = pcd.getMousePosition();

        if (playerData.getCurrentInstrument() != null)
        {
            ClientPlayerComponent cpc = playerData.getComponent(ClientPlayerComponent.class);
            float maxAimDist = 0;

            if (playerData.getCurrentInstrument() != null &&
                playerData.getCurrentInstrument().getInstrument().hasComponent(InstrumentAimComponent.class))
            {
                InstrumentAimComponent aim = playerData.getCurrentInstrument().getInstrument().getComponent(InstrumentAimComponent.class);
                maxAimDist = aim.getAimDistance();
            }
            else
            if (playerData.getCurrentInstrument() instanceof WeaponData)
            {
                WeaponData weaponData = ((WeaponData) playerData.getCurrentInstrument());
                MyWeaponComponent myWeaponComponent = weaponData.getComponent(MyWeaponComponent.class);

                if (myWeaponComponent != null)
                {
                    WeaponSlotComponent slot = myWeaponComponent.getCurrentSlot();

                    if (slot == null)
                        return;

                    maxAimDist = slot.getAimDistance().asFloat();
                }
            }

            WeaponAnimationComponentData cwcd =
                playerData.getCurrentInstrument().getComponent(WeaponAnimationComponentData.class);

            if (cwcd != null)
            {
                screenCenter.set(cwcd.getInstrumentLaunch().getX(), cwcd.getInstrumentLaunch().getY());
            }

            ClientMap.getMouseScale(mousePos.x, -mousePos.y, tmp);

            tmp.scl(BrainOutClient.ClientSett.getMouseSensitivity() * ClientConstants.Player.SENSITIVITY_MULTIPLIER);
            if (absolute)
            {
                pointPos.set(tmp.x, tmp.y);
            }
            else
            {
                pointPos.add(tmp.x, tmp.y);
            }
            tmp.set(pointPos);

            if (playerData.getCurrentInstrument() instanceof PlaceBlockData)
            {
                PlaceBlockData pb = ((PlaceBlockData) playerData.getCurrentInstrument());
                tmp.clamp(0, pb.getPlaceBlock().getMaxDistance());
            }

            posX = (int)(playerData.getX() + tmp.x);
            posY = (int)(playerData.getY() + tmp.y);

            constrainAim(maxAimDist);
        }
        else
        {
            ClientMap.getMouseScale(mousePos.x, -mousePos.y, tmp);

            tmp.scl(BrainOutClient.ClientSett.getMouseSensitivity() * ClientConstants.Player.SENSITIVITY_MULTIPLIER);
            pointPos.add(tmp.x, tmp.y);
            tmp.set(pointPos);

            float h = (Math.min(BrainOutClient.getWidth(), BrainOutClient.getHeight()) / Constants.Graphics.RES_SIZE) * 0.4f;

            pointPos.clamp(0, 20 + h);
        }

        playerData.setAngle(pointPos.angleDeg());
    }

    public boolean isControllerUsed()
    {
        return controller;
    }

    /** Radius of the low stance circle (the same formula ClientPlayerComponent uses to pick the stance). */
    private static float lowStanceRadius()
    {
        return (Math.min(BrainOutClient.getWidth(), BrainOutClient.getHeight()) / Constants.Graphics.RES_SIZE) * 0.16f; // low stance circle (was 0.4, then 0.25), keep in sync with ClientPlayerComponent
    }

    /** Max aim distance of the current instrument, as in setAimDirection; 0 if unknown. */
    private float currentMaxAimDistance()
    {
        InstrumentData current = getPlayerData().getCurrentInstrument();

        if (current == null)
            return 0;

        if (current.getInstrument().hasComponent(InstrumentAimComponent.class))
            return current.getInstrument().getComponent(InstrumentAimComponent.class).getAimDistance();

        if (current instanceof WeaponData)
        {
            MyWeaponComponent mwc = current.getComponent(MyWeaponComponent.class);
            WeaponSlotComponent slot = mwc != null ? mwc.getCurrentSlot() : null;
            if (slot != null)
                return slot.getAimDistance().asFloat();
        }

        return 0;
    }

    /**
     * Weapon stances on the mouse: without RMB the cursor stays inside the low stance circle
     * (weapon lowered); holding RMB raises the weapon and removes the inner limit.
     * Initial aim stops at contact; subsequent mouse movement slides along geometry and players. Paired pistols (RMB fires the
     * second one), other instruments and gamepads keep the old free cursor.
     */
    private void constrainAim(float maxAimDist)
    {
        PlayerData playerData = getPlayerData();
        ClientPlayerComponent cpc = playerData.getComponent(ClientPlayerComponent.class);

        if (cpc == null)
            return;

        Vector2 pointPos = cpc.getMousePosition();
        float h = lowStanceRadius();
        InstrumentData current = playerData.getCurrentInstrument();

        boolean rings = !controller && current instanceof WeaponData &&
            !((WeaponData) current).getWeapon().isPaired();

        if (!rings)
        {
            highStanceHeld = false;
            wasAimHeld = false;
            // paired pistols (akimbo) can't aim: the mark stays in the inner circle
            boolean paired = current instanceof WeaponData && ((WeaponData) current).getWeapon().isPaired();
            pointPos.clamp(0, paired ? h : maxAimDist + h);
            return;
        }

        boolean held = com.desertkun.brainout.controllers.KeyboardController.isAimHeld();
        highStanceHeld = held;

        if (held)
        {
            if (!wasAimHeld && pointPos.len() < 0.001f)
            {
                pointPos.set(h, 0).setAngleDeg(playerData.getAngle());
            }

            if (!wasAimHeld)
            {
                pointPos.nor().scl(Math.max(h, maxAimDist + h));
            }
            pointPos.clamp(0, Math.max(h, maxAimDist + h));
            float originX=playerData.getX(),originY=playerData.getY();
            WeaponAnimationComponentData animation=current.getComponent(WeaponAnimationComponentData.class);
            if (animation!=null)
            {
                originX=animation.getLaunchPointData().getX();
                originY=animation.getLaunchPointData().getY();
            }
            if (!wasAimHeld) cursorWorld.set(originX,originY);
            if (wasAimHeld && getMap() instanceof ClientMap)
                ((ClientMap)getMap()).visibilityMask.clampAim(playerData,cursorWorld);
            aimCollision.move(getMap(),playerData,cursorWorld.x,cursorWorld.y,
                originX+pointPos.x,originY+pointPos.y,cursorWorld,wasAimHeld,!wasAimHeld);
            if (getMap() instanceof ClientMap)
                ((ClientMap)getMap()).visibilityMask.clampAim(playerData,cursorWorld);
            pointPos.set(cursorWorld.x-originX,cursorWorld.y-originY);
        }
        else
        {
            // strictly inside: ClientPlayerComponent treats len >= h as the high stance
            pointPos.clamp(0, h * 0.98f);
        }

        wasAimHeld = held;
    }

    private boolean wasAimHeld, highStanceHeld;
    private final com.desertkun.brainout.data.AimCursorCollision aimCollision = new com.desertkun.brainout.data.AimCursorCollision();
    private final Vector2 cursorWorld = new Vector2();

    public float getAimCameraDistance() { return currentMaxAimDistance()+lowStanceRadius(); }

    /** RMB is held with an ordinary weapon: the high stance whose mark the camera follows. */
    public boolean isHighStanceHeld()
    {
        return highStanceHeld;
    }

    /**
     * High stance: the mark can't enter the inner circle. Pushing it inwards used to snap it to
     * the edge along the radius — crossing near the centre flipped it to the other side. Now the
     * mark slides along the edge by the part of the mouse move that goes along the circle.
     */
    private void slideAroundInnerCircle(float ox, float oy, float dx, float dy)
    {
        if (!highStanceHeld || controller ||
            !com.desertkun.brainout.controllers.KeyboardController.isAimHeld())
            return;

        ClientPlayerComponent cpc = getPlayerData().getComponent(ClientPlayerComponent.class);
        if (cpc == null)
            return;

        Vector2 pointPos = cpc.getMousePosition();
        float h = lowStanceRadius();
        float oldLen = (float) Math.sqrt(ox * ox + oy * oy);

        if (pointPos.len() >= h || oldLen < 0.001f)
            return;

        // tangent at the old point (counter-clockwise) and the mouse move along it
        float tx = -oy / oldLen, ty = ox / oldLen;
        float along = dx * tx + dy * ty;
        float angle = along / Math.max(h, oldLen);   // arc length -> radians

        float cos = MathUtils.cos(angle), sin = MathUtils.sin(angle);
        float nx = (ox * cos - oy * sin) / oldLen * h, ny = (ox * sin + oy * cos) / oldLen * h;
        pointPos.set(nx, ny);
    }

    /** Called every frame: pressing or releasing RMB moves the cursor without a mouse move. */
    private void constrainAimEveryFrame()
    {
        PlayerData playerData = getPlayerData();

        if (playerData == null || playerData.getCurrentInstrument() == null)
            return;

        constrainAim(currentMaxAimDistance());
        ClientPlayerComponent cpc=playerData.getComponent(ClientPlayerComponent.class);
        if (highStanceHeld && cpc!=null && !cpc.getMousePosition().isZero(.001f))
            playerData.setAngle(cpc.getMousePosition().angleDeg());
    }

    private void showDamageMarker(float x, float y, float angle)
    {
        ClientMap map = ((ClientMap) getMap());

        if (map == null)
            return;

        PlayerData playerData = getPlayerData();

        DamageEffectData ded = new DamageEffectData(new PointLaunchData(
                playerData.getX(), playerData.getY(), angle, playerData.getDimension()),
                "damage-marker", ClientConstants.Client.DAMAGE_TIMER);

        map.addEffect(ded);
    }

    private ActiveData hitTarget;

    private void showHitMarker(String collider, float x, float y, int dmg, int d)
    {
        ClientMap map = ((ClientMap) getMap());

        if (map == null)
            return;

        PlayerData playerData = getPlayerData();

        if (d >= 0 && collider != null && collider.equals("block"))
        {
            FlyingTextData flyingTextData = new FlyingTextData(String.valueOf(dmg), x, y,
                Map.FindDimension(d), "title-ingame-red");

            map.addActive(map.generateClientId(), flyingTextData, true);
        }
        else if (d >= 0 && dmg > 0 && "true".equals(BrainOutClient.PackageMgr.getDefine("lobby", "false")))
        {
            // hub: the damage dealt to a training dummy, above its head
            float tx = x, ty = y;
            ActiveData target = hitTarget;
            if (target != null && target.getMap() == map)
            {
                tx = target.getX();
                ty = target.getY() + 2.2f;
            }

            String text = collider != null && collider.equals("head") ? dmg + "!" : String.valueOf(dmg);
            FlyingTextData flyingTextData = new FlyingTextData(text, tx, ty,
                Map.FindDimension(d), "title-ingame-red");

            map.addActive(map.generateClientId(), flyingTextData, true);
        }

        boolean head = collider != null && collider.equals("head");
        hitSprite = head ? hitSpriteHead : hitSpriteBody;
        hitTimer = ClientConstants.Client.HIT_TIMER;
        String markerId = head ? "hit-marker-head-snd" : "hit-marker-snd";
        SoundEffect soundEffect = (SoundEffect)BrainOut.ContentMgr.get(markerId);
        map.addEffect(soundEffect, playerData.getLaunchData());
    }

    @Override
    public void init()
    {
        super.init();

        updatePlayerData();

        BrainOut.EventMgr.subscribe(Event.ID.simple, this);
        BrainOut.EventMgr.subscribe(Event.ID.damaged, this);
        BrainOut.EventMgr.subscribe(Event.ID.hitConfirmed, this);
        BrainOut.EventMgr.subscribe(Event.ID.ammoLoaded, this);

        switchInstrument();

        ClientPlayerComponent cpc = getPlayerData().getComponent(ClientPlayerComponent.class);

        if (cpc != null)
        {
            hitSpriteBody = new CenterSprite(BrainOutClient.getRegion("hit-marker"), cpc.getMouseLaunchData());
            hitSpriteHead = new CenterSprite(BrainOutClient.getRegion("hit-marker-head"), cpc.getMouseLaunchData());

            this.hitSprite = hitSpriteBody;
            cpc.setDisplayAim(true);
            cpc.setLerpAim(false);
        }

        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        if (poc != null)
        {
            Gdx.app.postRunnable(() ->
                    updateInstrument(poc.getCurrentInstrument(), null));
        }
    }

    @Override
    public void release()
    {
        ClientMap clientMap = ((ClientMap) getMap());

        if (clientMap != null)
            clientMap.getComponents().removeComponent(this, false);

        BrainOut.EventMgr.unsubscribe(Event.ID.simple, this);
        BrainOut.EventMgr.unsubscribe(Event.ID.damaged, this);
        BrainOut.EventMgr.unsubscribe(Event.ID.hitConfirmed, this);
        BrainOut.EventMgr.unsubscribe(Event.ID.ammoLoaded, this);

        super.release();
    }

    @Override
    public void render(Batch batch, RenderContext context)
    {
        super.render(batch, context);

        if (hitTimer > 0 && hitSprite != null)
        {
            hitSprite.setAlpha(hitTimer / ClientConstants.Client.HIT_TIMER);
            hitSprite.draw(batch);
        }
    }

    public void switchInstrument()
    {
        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        if (poc == null) return;

        Array<ConsumableRecord> records = poc.getConsumableContainer().queryRecords(
            record -> record.getItem() instanceof InstrumentConsumableItem
        );

        records.sort(Comparator.comparingInt(InstrumentConsumableItem::SortRecords));

        if (records.size == 0)
        {
            switchInstrument(null, null);

            return;
        }

        int index = records.indexOf(poc.getCurrentInstrumentRecord(), true);

        if (index == -1)
        {
            switchInstrument(records.get(0), null);
        }
        else
        {
            if (index >= records.size - 1)
            {
                switchInstrument(records.get(0), null);
            }
            else
            {
                switchInstrument(records.get(index + 1), null);
            }
        }

        updateInstrument(poc.getCurrentInstrument(), null);
    }

    public void switchInstrument(ConsumableRecord switchTo, String mode)
    {
        PlayerData playerData = getPlayerData();
        PlayerOwnerComponent poc = playerData.getComponent(PlayerOwnerComponent.class);

        if (poc.getCurrentInstrument() != null)
        {
            if (poc.getCurrentInstrument().isForceSelect())
            {
                return;
            }

            if (poc.getCurrentInstrument() instanceof WeaponData)
            {
                WeaponData weaponData = ((WeaponData) poc.getCurrentInstrument());

                MyWeaponComponent mwp = weaponData.getComponent(MyWeaponComponent.class);
                if (mwp != null)
                {
                    switch(mwp.getCurrentSlot().getState())
                    {
                        case reloadingBoth:
                        {
                            // can't escape this
                            return;
                        }
                        case loadMagazineRound:
                        {
                            mwp.getCurrentSlot().stopLoadingBullets();
                            break;
                        }
                    }
                }
            }
        }

        poc.setCurrentInstrument(switchTo);

        if (switchTo == null)
        {
            selectFirstInstrument(poc);
        }

        playerData.setCurrentInstrument(poc.getCurrentInstrument());
        BrainOutClient.ClientController.sendTCP(new SelectInstrumentMsg(switchTo));
        updateInstrument(poc.getCurrentInstrument(), mode);
    }

    private void updateInstrument(InstrumentData instrument, String mode)
    {
        ClientPlayerComponent cpc = getPlayerData().getComponent(ClientPlayerComponent.class);

        if (cpc != null)
        {
            cpc.updateInstrument(instrument, mode);
        }

        updateMoveDirection();
    }

    @Override
    protected boolean isEnabled()
    {
        PlayerData playerData = getPlayerData();

        if (playerData != null)
        {
            PlayerOwnerComponent poc = playerData.getComponent(PlayerOwnerComponent.class);

            if (poc != null)
            {
                return poc.isEnabled();
            }
        }

        return super.isEnabled();
    }

    @Override
    public void update(float dt)
    {
        if (!isEnabled())
        {
            meleeAfterReload = null;
            return;
        }

        updateQuickMelee(dt);
        constrainAimEveryFrame();
        if (hitTimer > 0)
        {
            hitTimer -= dt;
        }

        PlayerData playerData = getPlayerData();

        PlayerStatsComponentData hcd = playerData.getComponent(PlayerStatsComponentData.class);

        if (hcd != null)
        {
            if (hcd.getHealthValue() != prevHealth)
            {
                prevHealth = hcd.getHealthValue();

                BrainOut.EventMgr.sendEvent(SimpleEvent.obtain(SimpleEvent.Action.playerInfoUpdated));
            }
        }

        super.update(dt);

        ClientPlayerComponent cpc = playerData.getComponent(ClientPlayerComponent.class);

        if (cpc != null)
        {
            // check if we not anymore "don't wanna sit but can't"
            if ((state != Player.State.sit) && (cpc.getState() == Player.State.sit) && !hasTopContact())
            {
                SimplePhysicsComponentData phy = playerData.getComponentWithSubclass(SimplePhysicsComponentData.class);

                // add impulse so physics will detect head (since standing up is moving up)
                phy.addImpulse(0, 0.01f);

                cpc.setState(Player.State.normal);
                cpc.updateBottomAnimation();
                updateMoveDirection();
            }

            updateDirectionTimer -= dt;

            if (updateDirectionTimer < 0)
            {
                updateDirectionTimer = 0.25f;

                updateMoveDirection();
            }

            if (watchUpdateTimer < 0)
            {
                if (prevWatchPos.dst(cpc.getWatchX(), cpc.getWatchY()) > 1)
                {
                    prevWatchPos.set(cpc.getWatchX(), cpc.getWatchY());

                    BrainOutClient.ClientController.setWatchingPoint(prevWatchPos);
                }

                watchUpdateTimer = 1.0f;
            }
            else
            {
                watchUpdateTimer -= dt;
            }
        }
    }

    public void initInstrument(InstrumentData id, ConsumableRecord record)
    {
        if (id instanceof WeaponData)
        {
            WeaponData wd = ((WeaponData) id);

            if (wd.getComponent(MyWeaponComponent.class) == null)
            {
                MyWeaponComponent mwc = new MyWeaponComponent(wd, record);
                wd.addComponent(mwc);
                mwc.init();
            }
        }

        if (id instanceof ActivateInstrumentData)
        {
            ActivateInstrumentData td = ((ActivateInstrumentData) id);

            MyActivatorComponent mdc = new MyActivatorComponent(td, record);
            td.addComponent(mdc);
            mdc.init();
        }

        if (id instanceof GrenadeData)
        {
            GrenadeData td = ((GrenadeData) id);

            MyGrenadeComponent mdc = new MyGrenadeComponent(td, record);
            td.addComponent(mdc);
            mdc.init();
        }

        if (id instanceof ThrowableInstrumentData)
        {
            ThrowableInstrumentData td = ((ThrowableInstrumentData) id);

            MyThrowableComponent mdc = new MyThrowableComponent(td, record);
            td.addComponent(mdc);
            mdc.init();
        }

        if (id instanceof BoxData)
        {
            BoxData pd = ((BoxData) id);

            MyBoxComponent mdc = new MyBoxComponent(pd, record);
            pd.addComponent(mdc);
            mdc.init();
        }
        else
        if (id instanceof PlaceBlockData)
        {
            PlaceBlockData pd = ((PlaceBlockData) id);

            MyPlaceComponent mdc = new MyPlaceComponent(pd, record);
            pd.addComponent(mdc);
            mdc.init();
        }

        if (id.getInstrument().isForceSelect())
        {
            switchInstrument(record, Constants.Properties.SLOT_PRIMARY);
        }
    }

    public boolean dropItem(ConsumableRecord cnt, int amount, float angle)
    {
        PlayerData playerData = getPlayerData();

        if (playerData == null)
            return false;

        GameMode gameMode = BrainOutClient.ClientController.getGameMode();

        if (gameMode != null)
        {
            GameModeRealization realization = gameMode.getRealization();

            if (realization instanceof ClientRealization)
            {
                if (!((ClientRealization) realization).canDropConsumable(cnt))
                    return false;
            }
        }

        ClientMap map = ((ClientMap) getMap());

        if (map == null)
            return false;

        ChunkData chunk = map.getChunkAt(((int) playerData.getX()), ((int) playerData.getY()));

        if (chunk != null)
        {
            if (chunk.hasFlag(ChunkData.ChunkFlag.shootingDisabled))
                return false;
        }

        Content content = cnt.getItem().getContent();

        if ("instrument-binoculars".equals(content.getID())) return false;
        if (!(content instanceof ConsumableContent))
        {
            return false;
        }

        if (BrainOutClient.ClientController.isFreePlay())
        {
            if (content instanceof Weapon)
            {
                Weapon weapon = ((Weapon) content);

                if (weapon.getSlot() != null && weapon.getSlot().getID().equals("slot-melee"))
                {
                    return false;
                }
            }
        }
        else
        {
            if (!((ConsumableContent) content).isThrowable())
                return false;
        }

        PlayerOwnerComponent poc = getPlayerData().getComponent(PlayerOwnerComponent.class);

        ConsumableContainer container = poc.getConsumableContainer();
        amount = Math.min(amount, container.getAmount(cnt.getItem()));
        container.decConsumable(cnt, amount);
        selectFirstInstrument(poc);

        BrainOutClient.ClientController.sendTCP(new DropConsumableMsg(cnt, amount, angle));

        return true;
    }

    private void selectFirstInstrument(PlayerOwnerComponent poc)
    {
        if (getPlayerData().isWounded())
            return;

        if (getPlayerData().getCurrentInstrument() != null &&
            getPlayerData().getCurrentInstrument().isForceSelect())
        {
            return;
        }

        Slot instrumentSlot = null;

        ConsumableRecord record = poc.getCurrentInstrumentRecord();

        if (record != null)
        {
            if (record.getItem() instanceof InstrumentConsumableItem)
            {
                InstrumentConsumableItem ici = ((InstrumentConsumableItem) record.getItem());
                Instrument instrument = (Instrument) ici.getInstrumentData().getContent();

                if (instrument != null)
                {
                    instrumentSlot = instrument.getSlot();

                }
            }
        }

        Array<ConsumableRecord> records = poc.getConsumableContainer().queryRecords(
            r -> r.getItem() instanceof InstrumentConsumableItem
        );

        records.sort(Comparator.comparingInt(InstrumentConsumableItem::SortRecords));

        for (ConsumableRecord r: records)
        {
            if (r != record && r.getItem() instanceof InstrumentConsumableItem)
            {
                InstrumentConsumableItem ici = ((InstrumentConsumableItem) r.getItem());

                if (((Instrument) ici.getContent()).getSlot() == instrumentSlot)
                {
                    poc.setCurrentInstrument(r);
                    selectRecord(r, Constants.Properties.SLOT_PRIMARY);
                    return;
                }
            }
        }

        for (ConsumableRecord r: records)
        {
            poc.setCurrentInstrument(r);
            selectRecord(r, Constants.Properties.SLOT_PRIMARY);
            break;
        }
    }

    @Override
    public boolean hasUpdate()
    {
        return true;
    }

    @Override
    public boolean hasRender()
    {
        return false;
    }

    public int getPosX()
    {
        return posX;
    }

    public int getPosY()
    {
        return posY;
    }

    @Override
    protected float getInstrumentSpeedCoef(InstrumentData current)
    {
        float result = super.getInstrumentSpeedCoef(current);

        if (current instanceof WeaponData)
        {
            WeaponData wd = ((WeaponData) current);
            MyWeaponComponent myWeaponComponent = wd.getComponent(MyWeaponComponent.class);

            if (myWeaponComponent != null)
            {
                WeaponSlotComponent slot = myWeaponComponent.getSlot(Constants.Properties.SLOT_PRIMARY);
                result *= slot.getSpeedCoef();
            }
        }

        return result;
    }
}
