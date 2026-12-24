import { onMounted, onUnmounted } from 'vue'

/** Runs `load` on mount and then `intervalMs` after each run ends, while the
 * tab is visible, until unmount. */
export function usePolling(load: () => Promise<void>, intervalMs = 5000): void {
  let timer: ReturnType<typeof setTimeout> | undefined
  let stopped = false

  async function tick() {
    if (!document.hidden) await load()
    if (!stopped) timer = setTimeout(tick, intervalMs)
  }

  onMounted(tick)
  onUnmounted(() => {
    stopped = true
    clearTimeout(timer)
  })
}
