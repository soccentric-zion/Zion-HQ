import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import OperationsPanel from '../OperationsPanel.vue'
import { useAuthStore } from '@/stores/auth'
import type { Device } from '@/lib/types'

let posts: { path: string; body: string }[] = []

function button(text: string): HTMLButtonElement {
  return [...document.querySelectorAll('button')].find((b) => b.textContent?.trim() === text)!
}

describe('OperationsPanel', () => {
  beforeEach(() => {
    posts = []
    vi.stubGlobal('fetch', async (path: string, init: RequestInit = {}) => {
      if (init.method === 'POST') posts.push({ path, body: init.body as string })
      return new Response(JSON.stringify({ items: [], ok: true, command_id: 'c' }))
    })
  })
  afterEach(() => vi.unstubAllGlobals())

  it('asks for the device name before a factory reset', async () => {
    const pinia = createPinia()
    setActivePinia(pinia)
    useAuthStore().user = { id: '1', email: 'a@example.com', role: 'admin', created_at: '' }
    const device = { id: 'd1', name: 'line-1', pairing_state: 'authorized' } as Device
    const wrapper = mount(OperationsPanel, {
      props: { device },
      global: { plugins: [pinia] },
      attachTo: document.body,
    })
    await flushPromises()

    button('Factory reset').click()
    await flushPromises()
    expect(button('Confirm').disabled).toBe(true)
    const input = document.querySelector<HTMLInputElement>('input[aria-label="Device name"]')!
    input.value = 'line-1'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    button('Confirm').click()
    await flushPromises()
    expect(posts).toEqual([
      { path: '/api/devices/d1/factory-reset', body: '{"confirm_name":"line-1"}' },
    ])
    wrapper.unmount()
  })
})
