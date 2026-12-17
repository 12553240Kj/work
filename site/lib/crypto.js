// Расшифровка отчёта в браузере: PBKDF2-SHA256 → AES-256-GCM → gzip.
// Формат конверта совпадает с niche/site_crypto.py.

const REMEMBER_KEY = 'niche-report-key-v1';

function b64ToBytes(b64) {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToB64(bytes) {
  let bin = '';
  for (const b of new Uint8Array(bytes)) bin += String.fromCharCode(b);
  return btoa(bin);
}

export class WrongPassword extends Error {}

export function checkEnvelope(env) {
  if (!env || env.v !== 1 || env.kdf !== 'PBKDF2-SHA256') throw new Error('Неизвестный формат данных');
}

export async function deriveKey(password, env) {
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', hash: 'SHA-256', salt: b64ToBytes(env.salt), iterations: env.iter },
    base,
    { name: 'AES-GCM', length: 256 },
    true,
    ['decrypt'],
  );
}

async function gunzip(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).text();
}

export async function decryptWithKey(key, env) {
  checkEnvelope(env);
  let plain;
  try {
    plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64ToBytes(env.iv) }, key, b64ToBytes(env.ct));
  } catch {
    throw new WrongPassword('Неверный пароль');
  }
  return JSON.parse(await gunzip(plain));
}

export async function decryptWithPassword(password, env) {
  checkEnvelope(env);
  const key = await deriveKey(password, env);
  return { key, data: await decryptWithKey(key, env) };
}

// «Запомнить на этом устройстве»: храним выведенный ключ (не пароль) вместе с солью.
// Если отчёт перешифрован с новой солью, сохранённый ключ просто не подойдёт.
export async function rememberKey(key, env, storage = localStorage) {
  const raw = await crypto.subtle.exportKey('raw', key);
  storage.setItem(REMEMBER_KEY, JSON.stringify({ salt: env.salt, key: bytesToB64(raw) }));
}

export async function recallKey(env, storage = localStorage) {
  try {
    const saved = JSON.parse(storage.getItem(REMEMBER_KEY) ?? 'null');
    if (!saved || saved.salt !== env.salt) return null;
    return await crypto.subtle.importKey('raw', b64ToBytes(saved.key), 'AES-GCM', false, ['decrypt']);
  } catch {
    return null;
  }
}

export function forgetKey(storage = localStorage) {
  storage.removeItem(REMEMBER_KEY);
}
