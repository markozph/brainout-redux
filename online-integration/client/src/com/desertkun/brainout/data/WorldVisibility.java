package com.desertkun.brainout.data;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.graphics.GL20;
import com.badlogic.gdx.graphics.g2d.Batch;
import com.badlogic.gdx.graphics.glutils.ShapeRenderer;
import com.badlogic.gdx.math.MathUtils;
import com.badlogic.gdx.math.Vector2;
import com.badlogic.gdx.utils.FloatArray;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.Constants;
import com.desertkun.brainout.client.states.CSGame;
import com.desertkun.brainout.data.active.PlayerData;
import com.desertkun.brainout.data.block.BlockData;
import com.desertkun.brainout.data.components.SimplePhysicsComponentData;
import com.desertkun.brainout.data.interfaces.RenderContext;
import com.desertkun.brainout.data.interfaces.Renderable;

/** A world-space visibility polygon, rasterized into the scene's stencil buffer.
 * The GPU clips fragments, not whole actors: a foot through a doorway stays visible.
 * Terrain is always drawn; only dynamic layers are stencil-tested. */
public final class WorldVisibility
{
    private static final int[] WALL_LAYERS = {Constants.Layers.BLOCK_LAYER_FOREGROUND, Constants.Layers.BLOCK_LAYER_UPPER};
    private final ClientMap map;
    private ShapeRenderer shapes;
    private final FloatArray angles = new FloatArray();
    private final FloatArray points = new FloatArray();
    private final Vector2 direction = new Vector2();
    private float eyeX, eyeY, radius;
    private boolean enabled;
    private long polygonTime;
    private float polygonX, polygonY, polygonRadius, polygonCamX = Float.NaN, polygonCamY;

    private static float sq(float v) { return v * v; }

    private com.esotericsoftware.spine.Skeleton headSkeleton;
    private com.esotericsoftware.spine.Bone headBone;
    private final Vector2 headPoint = new Vector2();

    public WorldVisibility(ClientMap map) { this.map = map; }

    public static boolean isSolidSurface(BlockData block)
    {
        if (!(block instanceof com.desertkun.brainout.data.block.ConcreteBD)) return false;
        com.desertkun.brainout.content.block.contact.ContactShape shape =
            ((com.desertkun.brainout.data.block.ConcreteBD)block).getContactShape();
        return !(shape instanceof com.desertkun.brainout.content.block.contact.CSPlatform) &&
            !(shape instanceof com.desertkun.brainout.content.block.contact.CSTriangleNoBullets) &&
            !(shape instanceof com.desertkun.brainout.content.block.contact.CSTeamLimit);
    }

    private boolean opaque(int x, int y)
    {
        for (int layer : WALL_LAYERS)
        {
            BlockData block = map.getBlockAt(x, y, layer);
            if (isSolidSurface(block) && !block.getCreator().isCanBeSeenTrough()) return true;
        }
        return false;
    }

    /** Grid DDA never skips a one-tile wall, even on diagonal rays. */
    private float cast(float angle)
    {
        float dx = MathUtils.cos(angle), dy = MathUtils.sin(angle);
        direction.set(dx, dy);
        int x = MathUtils.floor(eyeX), y = MathUtils.floor(eyeY);
        int sx = dx >= 0 ? 1 : -1, sy = dy >= 0 ? 1 : -1;
        float stepX = Math.abs(dx) < 0.000001f ? Float.POSITIVE_INFINITY : Math.abs(1 / dx);
        float stepY = Math.abs(dy) < 0.000001f ? Float.POSITIVE_INFINITY : Math.abs(1 / dy);
        float tx = (dx >= 0 ? x + 1 - eyeX : eyeX - x) * stepX;
        float ty = (dy >= 0 ? y + 1 - eyeY : eyeY - y) * stepY;
        float entered = 0;
        while (entered < radius)
        {
            float leave = Math.min(radius, Math.min(tx, ty));
            if (opaque(x, y))
            {
                // Respect partial blocks/slopes instead of treating every tile as a solid square.
                for (float t = entered + 0.001f; t <= leave + 0.001f; t += 0.04f)
                {
                    float px = eyeX + dx * t, py = eyeY + dy * t;
                    for (int layer : WALL_LAYERS)
                    {
                        BlockData b = map.getBlockAt(x, y, layer);
                        if (isSolidSurface(b) && !b.getCreator().isCanBeSeenTrough() &&
                            b.isContact(null, px - x, py - y, null, direction, 0, map, x, y)) return t;
                    }
                }
            }
            if (tx < ty) { entered = tx; tx += stepX; x += sx; }
            else { entered = ty; ty += stepY; y += sy; }
        }
        return radius;
    }

    private void updateEye(PlayerData player)
    {
        SimplePhysicsComponentData physics = player.getComponentWithSubclass(SimplePhysicsComponentData.class);
        eyeX = player.getX();
        eyeY = player.getY() + (physics == null ? 0.5f : physics.getHalfSize().y * 0.8f);
        // revive: look from the head, not the chest: middle of the skeleton's "head" bone in world
        // space (follows sitting, lying, leaning). Falls back to the body point if the head is
        // missing, far off or inside a wall.
        com.desertkun.brainout.data.components.AnimationComponentData anim =
            player.getComponentWithSubclass(com.desertkun.brainout.data.components.AnimationComponentData.class);
        if (anim != null && anim.getSkeleton() != null)
        {
            if (headSkeleton != anim.getSkeleton())
            {
                headSkeleton = anim.getSkeleton();
                headBone = headSkeleton.findBone("head");
            }
            if (headBone != null)
            {
                headPoint.set(headBone.getData().getLength() * 0.5f, 0);
                headBone.localToWorld(headPoint);
                if (Math.abs(headPoint.x - player.getX()) < 4 && Math.abs(headPoint.y - player.getY()) < 5 &&
                    !opaque(MathUtils.floor(headPoint.x), MathUtils.floor(headPoint.y)))
                {
                    eyeX = headPoint.x;
                    eyeY = headPoint.y;
                }
            }
        }
    }

    /** Project an ADS mark onto the current visible region, using the renderer's exact eye and walls. */
    public boolean clampAim(PlayerData player, Vector2 point)
    {
        updateEye(player);
        float dx=point.x-eyeX,dy=point.y-eyeY;
        float length=(float)Math.sqrt(dx*dx+dy*dy);
        if(length<.0001f)return false;
        float previousRadius=radius;
        radius=length;
        float hit;
        try { hit=cast(MathUtils.atan2(dy,dx)); } finally { radius=previousRadius; }
        if(hit>=length)return false;
        float fraction=Math.max(0,hit-.06f)/length;
        point.set(eyeX+dx*fraction,eyeY+dy*fraction);
        return true;
    }

    public void begin(Batch batch, RenderContext context)
    {
        CSGame game = BrainOutClient.ClientController.getState(CSGame.class);
        PlayerData player = game == null ? null : game.getPlayerData();
        enabled = player != null && player.isAlive() && player.getMap() == map;
        if (!enabled) return;
        updateEye(player);
        // Cover the entire camera, including a camera panned away from the player.
        float w = ((com.badlogic.gdx.graphics.OrthographicCamera)context.camera).viewportWidth * ((com.badlogic.gdx.graphics.OrthographicCamera)context.camera).zoom;
        float h = ((com.badlogic.gdx.graphics.OrthographicCamera)context.camera).viewportHeight * ((com.badlogic.gdx.graphics.OrthographicCamera)context.camera).zoom;
        // Area that matters: the camera rectangle plus the eye (the camera can be panned away).
        float camX = context.camera.position.x, camY = context.camera.position.y;
        float viewMinX = Math.min(camX - w / 2, eyeX), viewMaxX = Math.max(camX + w / 2, eyeX);
        float viewMinY = Math.min(camY - h / 2, eyeY), viewMaxY = Math.max(camY + h / 2, eyeY);
        radius = (float)Math.sqrt(Math.max(sq(viewMinX - eyeX), sq(viewMaxX - eyeX)) +
            Math.max(sq(viewMinY - eyeY), sq(viewMaxY - eyeY))) + 2;
        // revive: this used to be rebuilt every frame over a (2 * radius)^2 square with rays to every
        // corner of every wall tile: ~26 000 rays and 7-12 ms of CPU per frame, the FPS drop on weaker
        // PCs. Now: rebuild only when the eye or the view moved (and 4 times a second for broken
        // blocks), corners only inside the view box, and only corners where the wall outline turns.
        long now = System.currentTimeMillis();
        if (polygonX != eyeX || polygonY != eyeY || polygonRadius != radius || polygonCamX != camX ||
            polygonCamY != camY || now - polygonTime > 250)
        {
        polygonTime = now;
        polygonX = eyeX; polygonY = eyeY; polygonRadius = radius; polygonCamX = camX; polygonCamY = camY;
        angles.clear(); points.clear();
        for (int i = 0; i < 720; i++) angles.add(i * MathUtils.PI2 / 720);
        // A shadow edge that crosses the view starts at a corner inside the view box: the box is
        // convex and holds the eye, so a ray from the eye that leaves it never comes back.
        int minX = Math.max(0, MathUtils.floor(viewMinX) - 1), maxX = Math.min(map.getWidth(), MathUtils.ceil(viewMaxX) + 1);
        int minY = Math.max(0, MathUtils.floor(viewMinY) - 1), maxY = Math.min(map.getHeight(), MathUtils.ceil(viewMaxY) + 1);
        for (int x = minX; x <= maxX; x++) for (int y = minY; y <= maxY; y++)
        {
            // corner point (x, y) between the cells (x-1..x, y-1..y)
            boolean a1 = opaque(x - 1, y - 1), a2 = opaque(x, y - 1), a3 = opaque(x - 1, y), a4 = opaque(x, y);
            int n = (a1 ? 1 : 0) + (a2 ? 1 : 0) + (a3 ? 1 : 0) + (a4 ? 1 : 0);
            // 0 / 4: no wall here; 2 side by side: a straight wall, the outline does not turn
            // (two cells on a diagonal, a1 == a4, do make a corner)
            if (n == 0 || n == 4 || (n == 2 && a1 != a4)) continue;
            float a = MathUtils.atan2(y - eyeY, x - eyeX);
            angles.add(a-0.00002f); angles.add(a); angles.add(a+0.00002f);
        }
        // atan2 and regular rays must share the same angular interval.
        for (int i=0; i<angles.size; i++) angles.set(i, (angles.get(i)+MathUtils.PI2)%MathUtils.PI2);
        angles.sort();
        for (int i=0; i<angles.size; i++)
        {
            float a=angles.get(i), distance=cast(a);
            points.add(eyeX+MathUtils.cos(a)*distance); points.add(eyeY+MathUtils.sin(a)*distance);
        }
        }
        batch.end();
        rasterize(context.camera);
        batch.begin();
    }

    /** Restore the same polygon on the current framebuffer after post-processing. */
    public void rasterize(com.badlogic.gdx.graphics.Camera camera)
    {
        if (!enabled) return;
        if (shapes == null) shapes = new ShapeRenderer();
        Gdx.gl.glEnable(GL20.GL_STENCIL_TEST);
        Gdx.gl.glStencilMask(0xff);
        Gdx.gl.glClearStencil(0);
        Gdx.gl.glClear(GL20.GL_STENCIL_BUFFER_BIT);
        Gdx.gl.glStencilFunc(GL20.GL_ALWAYS, 1, 0xff);
        Gdx.gl.glStencilOp(GL20.GL_KEEP, GL20.GL_KEEP, GL20.GL_REPLACE);
        Gdx.gl.glColorMask(false,false,false,false);
        shapes.setProjectionMatrix(camera.combined);
        shapes.begin(ShapeRenderer.ShapeType.Filled);
        for (int i=0; i<points.size; i+=2)
        {
            int next=(i+2)%points.size;
            shapes.triangle(eyeX,eyeY,points.get(i),points.get(i+1),points.get(next),points.get(next+1));
        }
        shapes.end();
        Gdx.gl.glColorMask(true,true,true,true);
        Gdx.gl.glStencilMask(0);
        Gdx.gl.glStencilOp(GL20.GL_KEEP,GL20.GL_KEEP,GL20.GL_KEEP);
        Gdx.gl.glDisable(GL20.GL_STENCIL_TEST);
        clipOn = false;
    }

    // revive: the clip state is remembered, the batch is flushed only when it really changes.
    // Before, every active object of the map flushed the batch twice (clip on / clip off), so
    // ~400 decoration sprites + players + particles became ~1000 separate draw calls per frame:
    // the FPS drop on weak (integrated) GPUs. The picture is the same: the stencil state at each
    // draw does not change.
    private boolean clipOn;

    public void clip(Batch batch, boolean on)
    {
        if (!enabled || on == clipOn) return;
        batch.flush();
        clip(on);
    }

    public void clip(boolean on)
    {
        if (!enabled) return;
        clipOn = on;
        if (on) { Gdx.gl.glEnable(GL20.GL_STENCIL_TEST); Gdx.gl.glStencilFunc(GL20.GL_EQUAL,1,0xff); }
        else Gdx.gl.glDisable(GL20.GL_STENCIL_TEST);
    }

    public void shade(Batch batch, RenderContext context)
    {
        if (!enabled) return;
        batch.end();
        Gdx.gl.glEnable(GL20.GL_STENCIL_TEST);
        Gdx.gl.glStencilFunc(GL20.GL_EQUAL,0,0xff);
        Gdx.gl.glEnable(GL20.GL_BLEND);
        Gdx.gl.glBlendFunc(GL20.GL_SRC_ALPHA,GL20.GL_ONE_MINUS_SRC_ALPHA);
        shapes.setProjectionMatrix(context.camera.combined);
        shapes.begin(ShapeRenderer.ShapeType.Filled);
        shapes.setColor(0f,0f,0f,0.24f);
        shapes.rect(eyeX-radius,eyeY-radius,radius*2,radius*2);
        shapes.end();
        Gdx.gl.glDisable(GL20.GL_STENCIL_TEST);
        clipOn = false;
        Gdx.gl.glStencilMask(0xff);
        batch.begin();
    }

    public Renderable marker(final boolean first)
    {
        return new Renderable() {
            public void render(Batch b, RenderContext c) { if(first) begin(b,c); else shade(b,c); }
            public boolean hasRender() { return true; }
            public int getZIndex() { return 0; }
            public int getLayer() { return 0; }
        };
    }

    public Renderable wrap(final Renderable original)
    {
        return new Renderable() {
            public void render(Batch b, RenderContext c) {
                clip(b,true);
                try { original.render(b,c); } finally { clip(b,false); }
            }
            public boolean hasRender() { return true; }
            public int getZIndex() { return original.getZIndex(); }
            public int getLayer() { return original.getLayer(); }
        };
    }

    public static boolean isMapDecoration(com.desertkun.brainout.data.active.ActiveData active)
    {
        if (active instanceof PlayerData) return false;
        // Campfires are physics items, but their flame belongs to the environment.
        if (active.getComponent(com.desertkun.brainout.data.components.ClientCampFireComponentData.class)!=null) return true;
        if (active.getComponentWithSubclass(SimplePhysicsComponentData.class)!=null) return false;
        return active instanceof com.desertkun.brainout.data.active.AnimationData ||
            active instanceof com.desertkun.brainout.data.active.SpriteData ||
            active.getComponent(com.desertkun.brainout.data.components.ActiveParticleComponentData.class)!=null;
    }

    public Renderable effects(final com.desertkun.brainout.data.containers.CompleteDataContainer<com.desertkun.brainout.data.effect.EffectData> effects)
    {
        return new Renderable() {
            public void render(Batch b, RenderContext c) {
                try {
                    for (com.desertkun.brainout.data.effect.EffectData effect : effects) {
                        clip(b,!effect.isEnvironment()); effect.render(b,c);
                    }
                } finally { clip(b,false); }
            }
            public boolean hasRender(){return true;}
            public int getZIndex(){return 0;}
            public int getLayer(){return 0;}
        };
    }

    public void dispose() { if(shapes != null) shapes.dispose(); }
}
