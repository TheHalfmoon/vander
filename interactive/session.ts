/** Node client for the loopback-only offline form. No redirects or remote origins. */
export class SessionClient {
  #origin: string
  constructor(origin: string) {
    if (!/^http:\/\/127\.0\.0\.1:[1-9][0-9]{0,4}$/.test(origin) || new URL(origin).origin !== origin)
      throw Error('Loopback origin required')
    this.#origin = origin
  }
  async #post(action: string, token: string, headers: Record<string,string> = {}) {
    if (!/^[A-Za-z0-9_-]{32,128}$/.test(token)) throw Error('Invalid credential')
    const response = await fetch(this.#origin + '/' + action, {
      method:'POST', redirect:'error', cache:'no-store', credentials:'omit',
      headers:{Origin:this.#origin, Authorization:'Bearer ' + token, ...headers},
      signal:AbortSignal.timeout(5000)
    })
    if (!response.ok) throw Error('Session request denied ' + response.status)
    return response
  }
  async invite(owner: string, mode: 'invite'|'control'|'review' = 'invite') {
    if (!['invite','control','review'].includes(mode)) throw Error('Unsupported invitation')
    return (await this.#post(mode, owner)).text()
  }
  async revoke(owner: string) { await this.#post('revoke', owner) }
  async audit(owner: string) { return (await this.#post('audit', owner)).json() }
  async join(invitation: string) {
    const handle = await (await this.#post('join', invitation)).text()
    const png = async (action: string) => {
      const response = await this.#post(action, handle)
      if (response.status === 204) return null
      if (response.headers.get('Content-Type') !== 'image/png') throw Error('Expected PNG')
      return new Uint8Array(await response.arrayBuffer())
    }
    return {
      frame: () => png('frame'),
      capture: () => png('capture'),
      playback: () => png('playback'),
      recording: async (enable: boolean) => {
        if (typeof enable !== 'boolean') throw Error('Boolean required')
        await this.#post(enable ? 'record' : 'pause', handle)
      },
      update: async (version: string) => {
        if (!/^[a-zA-Z0-9_.-]{1,20}$/.test(version)) throw Error('Invalid version')
        await this.#post('input', handle, {'X-Version':version})
      }
    }
  }
}
