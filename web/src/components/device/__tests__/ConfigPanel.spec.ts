import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import ConfigPanel from '../ConfigPanel.vue'
import { useAuthStore } from '@/stores/auth'
import type { Device, UserRole } from '@/lib/types'

const push = {
  id: 'p1',
  revision: 3,
  daemons: ['networkd'],
  status: 'partial',
  created_by: null,
  created_at: '2026-12-01T00:00:00Z',
  last_sent_at: null,
  reported_at: null,
  error: null,
  kept_local_paths: ['networkd.dns'],
}

let requests: { method: string; path: string; body: unknown }[] = []

function respond(method: string, path: string): [number, unknown] {
  if (method === 'POST') return [409, { detail: 'revision 4 was sent since you opened this page' }]
  if (path.endsWith('/documents'))
    return [
      200,
      { latest_revision: 3, documents: { networkd: { revision: 3, status: 'partial', yaml: 'a: 1' } } },
    ]
  return [
    200,
    {
      device_revision: 3,
      latest_revision: 3,
      daemons: ['networkd', 'ota'],
      items: [push],
      page: { total: 1, limit: 20, offset: 0 },
    },
  ]
}

async function mountAs(role: UserRole) {
  const pinia = createPinia()
  setActivePinia(pinia)
  useAuthStore().user = { id: '1', email: 'a@example.com', role, created_at: '' }
  const device = { id: 'd1', pairing_state: 'authorized' } as Device
  const wrapper = mount(ConfigPanel, { props: { device }, global: { plugins: [pinia] } })
  await flushPromises()
  return wrapper
}

describe('ConfigPanel', () => {
  beforeEach(() => {
    requests = []
    vi.stubGlobal('fetch', async (path: string, init: RequestInit = {}) => {
      const method = init.method ?? 'GET'
      requests.push({ method, path, body: init.body ? JSON.parse(init.body as string) : null })
      const [status, body] = respond(method, path)
      return new Response(JSON.stringify(body), { status })
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('shows the result and the settings the device kept', async () => {
    const wrapper = await mountAs('viewer')
    expect(wrapper.text()).toContain('partial')
    expect(wrapper.text()).toContain('networkd.dns')
    expect(wrapper.find('select').exists()).toBe(false)
    expect(requests.some((r) => r.path.endsWith('/documents'))).toBe(false)
    wrapper.unmount()
  })

  it('sends the edited document with the revision it was based on, and shows a conflict', async () => {
    const wrapper = await mountAs('admin')
    await wrapper.find('select').setValue('networkd')
    await flushPromises()
    const send = wrapper.findAll('button').find((b) => b.text() === 'Sign and send')!
    expect(send.attributes('disabled')).toBeDefined() // nothing changed yet
    await wrapper.find('textarea').setValue('a: 2')
    await send.trigger('click')
    await flushPromises()
    expect(requests.find((r) => r.method === 'POST')).toEqual({
      method: 'POST',
      path: '/api/devices/d1/config',
      body: { base_revision: 3, documents: { networkd: 'a: 2' } },
    })
    expect(wrapper.text()).toContain('revision 4 was sent')
    // The operator's text survives the refusal.
    expect((wrapper.find('textarea').element as HTMLTextAreaElement).value).toBe('a: 2')
    wrapper.unmount()
  })
})
