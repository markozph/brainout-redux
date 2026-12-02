// BrainOut Redux — markozph. Signaling only: no media or game packet relay.
const TTL = 10 * 60 * 1000;
const LIMIT = 65536;
const headers = {"content-type":"application/json; charset=utf-8", "cache-control":"no-store"};
const reply = (data, status=200) => new Response(JSON.stringify(data), {status, headers});
const random = n => Array.from(crypto.getRandomValues(new Uint8Array(n)), x=>x.toString(16).padStart(2,"0")).join("");
const hash = async text => Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))), x=>x.toString(16).padStart(2,"0")).join("");

export const schema = `CREATE TABLE IF NOT EXISTS rooms (
 id TEXT PRIMARY KEY, expires INTEGER NOT NULL, host_hash TEXT NOT NULL,
 guest_hash TEXT, offer TEXT, answer TEXT
); CREATE INDEX IF NOT EXISTS rooms_expiry ON rooms(expires);`;

async function body(request) {
  if (!request.headers.get("content-type")?.startsWith("application/json")) throw new Error("json");
  if (!request.body) return {};
  const reader=request.body.getReader(); let total=0; const chunks=[];
  while (true) {
    const {value,done}=await reader.read(); if(done)break;
    total+=value.length;
    if(total>LIMIT){await reader.cancel();throw new Error("size");}
    chunks.push(value);
  }
  const bytes=new Uint8Array(total);let offset=0;
  for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
  return JSON.parse(new TextDecoder().decode(bytes));
}

function validSignal(signal, type) {
  return signal && signal.protocol==="brainout-direct-probe/2" && signal.type===type
    && signal.test_mode==="vpn" && /^[a-f0-9]{32}$/.test(signal.session)
    && Number.isFinite(signal.created) && Math.abs(Date.now()/1000-signal.created)<900
    && typeof signal.sdp==="string" && signal.sdp.length<48000
    && signal.sdp.includes("m=application") && !signal.sdp.includes(" typ relay");
}

export default {
  async fetch(request, env) {
    try {
      const path=new URL(request.url).pathname;
      if(path==="/health" && request.method==="GET")
        return reply({service:"brainout-redux-signaling", version:1, relay:false, ready:!!env.DB});
      if(!env.DB)return reply({error:"Server database is not configured"},503);
      const now=Date.now();
      if(path==="/v1/rooms" && request.method==="POST") {
        await body(request);
        await env.DB.prepare("CREATE TABLE IF NOT EXISTS rooms(id TEXT PRIMARY KEY,expires INTEGER NOT NULL,host_hash TEXT NOT NULL,guest_hash TEXT,offer TEXT,answer TEXT)").run();
        await env.DB.prepare("CREATE INDEX IF NOT EXISTS rooms_expiry ON rooms(expires)").run();
        await env.DB.prepare("DELETE FROM rooms WHERE expires <= ?").bind(now).run();
        const row=await env.DB.prepare("SELECT count(*) AS n FROM rooms").first();
        if(row.n>=128)return reply({error:"Test room capacity reached; retry later"},429);
        const id=random(8), token=random(32), expires=now+TTL;
        await env.DB.prepare("INSERT INTO rooms(id,expires,host_hash) VALUES(?,?,?)").bind(id,expires,await hash(token)).run();
        return reply({room:id, token, expires},201);
      }
      const match=/^\/v1\/rooms\/([a-f0-9]{16})(?:\/(join|offer|answer))?$/.exec(path);
      if(!match)return reply({error:"Not found"},404);
      const [,id,action]=match;
      let row=await env.DB.prepare("SELECT * FROM rooms WHERE id=? AND expires>?").bind(id,now).first();
      if(!row)return reply({error:"Room expired or does not exist"},404);
      if(action==="join" && request.method==="POST") {
        await body(request);
        const token=random(32);
        const result=await env.DB.prepare("UPDATE rooms SET guest_hash=? WHERE id=? AND guest_hash IS NULL AND expires>? RETURNING id")
          .bind(await hash(token),id,now).first();
        if(!result)return reply({error:"Room already has a guest"},409);
        return reply({room:id,token,expires:row.expires});
      }
      const token=request.headers.get("authorization")?.replace(/^Bearer /,"")||"";
      if(!/^[a-f0-9]{64}$/.test(token))return reply({error:"Unauthorized"},403);
      const digest=await hash(token), host=digest===row.host_hash, guest=digest===row.guest_hash;
      if(!host&&!guest)return reply({error:"Unauthorized"},403);
      if(!action && request.method==="GET")
        return reply({joined:!!row.guest_hash,offer:row.offer?JSON.parse(row.offer):null,
          answer:row.answer?JSON.parse(row.answer):null,expires:row.expires});
      if(!action && request.method==="DELETE" && host){
        await env.DB.prepare("DELETE FROM rooms WHERE id=?").bind(id).run();return reply({ok:true});
      }
      if(request.method==="POST" && ((action==="offer"&&host)||(action==="answer"&&guest))){
        const data=await body(request), signal=data.signal;
        if(!validSignal(signal,action))return reply({error:"Invalid connection signal"},400);
        if(action==="offer"&&!row.guest_hash)return reply({error:"Guest not ready"},409);
        if(action==="answer"&&(!row.offer||JSON.parse(row.offer).session!==signal.session))
          return reply({error:"Wrong connection session"},409);
        const content=JSON.stringify(signal);
        if(row[action] && row[action]!==content)return reply({error:"Signal already set"},409);
        // Column is selected from fixed route alternatives, never from request data.
        await env.DB.prepare(`UPDATE rooms SET ${action}=? WHERE id=? AND expires>?`).bind(content,id,now).run();
        return reply({ok:true});
      }
      return reply({error:"Forbidden operation"},403);
    } catch(error) {
      if(error instanceof SyntaxError||["size","json"].includes(error.message))return reply({error:"Invalid or oversized JSON"},400);
      // Avoid exposing SDP, tokens, database internals or addresses in errors/logs.
      return reply({error:"Signaling temporarily unavailable"},503);
    }
  },
  async scheduled(event,env){
    await env.DB.prepare("DELETE FROM rooms WHERE expires <= ?").bind(Date.now()).run();
  }
};
