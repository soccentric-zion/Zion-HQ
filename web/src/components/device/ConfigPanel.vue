<script setup lang="ts">
import { computed, ref } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatTime, statusTone, words } from '@/lib/format'
import type { ConfigDocumentsResponse, ConfigPushListResponse, Device } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Table from '@/components/ui/Table.vue'

const props = defineProps<{ device: Device }>()
const auth = useAuthStore()

const history = ref<ConfigPushListResponse | null>(null)
const loadError = ref('')

const editing = ref('') // daemon name
const sent = ref<ConfigDocumentsResponse | null>(null)
const text = ref('')
const busy = ref(false)
const message = ref('')
const error = ref('')

async function load() {
  try {
    history.value = await api.config.list(props.device.id)
    loadError.value = ''
  } catch {
    loadError.value = 'Could not load configuration history.'
  }
}
usePolling(load)

const latest = computed(() => history.value?.items[0] ?? null)
const original = computed(() => sent.value?.documents[editing.value]?.yaml ?? '')

async function edit(daemon: string) {
  editing.value = ''
  message.value = ''
  error.value = ''
  if (!daemon) return
  try {
    // Fetched when the editor opens, so that its revision matches the text.
    sent.value = await api.config.documents(props.device.id)
    editing.value = daemon
    text.value = original.value
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Could not load the document.'
  }
}

async function push() {
  if (!sent.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await api.config.push(props.device.id, sent.value.latest_revision, {
      [editing.value]: text.value,
    })
    message.value = `Revision ${result.revision} queued.`
    editing.value = ''
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Could not send the configuration.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Card v-if="loadError && !history" class="p-6 text-sm text-danger">{{ loadError }}</Card>
  <Card v-else-if="!history" class="p-6 text-sm text-muted-foreground">Loading…</Card>
  <div v-else class="space-y-6">
    <Card class="p-6 text-sm">
      <div class="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <div>
          <div class="text-muted-foreground">Revision on the device</div>
          <div class="mt-1">{{ history.device_revision || 'none from HQ' }}</div>
        </div>
        <div>
          <div class="text-muted-foreground">Latest revision from HQ</div>
          <div class="mt-1">{{ history.latest_revision || '—' }}</div>
        </div>
        <div v-if="latest">
          <div class="text-muted-foreground">Result</div>
          <Badge class="mt-1" :tone="statusTone(latest.status)">{{ words(latest.status) }}</Badge>
        </div>
      </div>
      <p v-if="latest?.error" class="mt-4 text-danger">{{ latest.error }}</p>
      <div v-if="latest?.kept_local_paths.length" class="mt-4">
        <p>These settings were edited on the device and kept their local value:</p>
        <ul class="mt-1 list-inside list-disc text-muted-foreground">
          <li v-for="path in latest.kept_local_paths" :key="path">
            <code class="text-xs">{{ path }}</code>
          </li>
        </ul>
      </div>
    </Card>

    <Card v-if="auth.hasRole('admin')" class="p-6 text-sm">
      <h3 class="text-sm font-semibold">Send configuration</h3>
      <p class="mt-1 text-muted-foreground">
        The whole document is signed and sent. The device checks it, and keeps settings that were edited locally.
      </p>
      <select
        :value="editing"
        aria-label="Daemon"
        class="mt-3 h-9 w-full max-w-xs rounded-md border border-border bg-surface px-3 text-sm"
        :disabled="device.pairing_state !== 'authorized'"
        @change="edit(($event.target as HTMLSelectElement).value)"
      >
        <option value="">Choose a daemon…</option>
        <option v-for="d in history.daemons" :key="d" :value="d">{{ d }}</option>
      </select>
      <p v-if="device.pairing_state !== 'authorized'" class="mt-2 text-muted-foreground">
        The device must be paired first.
      </p>

      <template v-if="editing && sent">
        <p class="mt-3 text-muted-foreground">
          <template v-if="sent.documents[editing]">
            Last sent in revision {{ sent.documents[editing]!.revision }} ({{
              words(sent.documents[editing]!.status)
            }}).
          </template>
          <template v-else>
            HQ has not sent a document for {{ editing }} yet, and does not know its current one.
          </template>
        </p>
        <textarea
          v-model="text"
          aria-label="YAML document"
          rows="14"
          spellcheck="false"
          class="mt-2 w-full rounded-md border border-border bg-surface p-3 font-mono text-xs focus-visible:border-accent"
        />
        <div class="mt-3 flex gap-2">
          <Button :disabled="busy || !text.trim() || text === original" @click="push">{{
            busy ? 'Sending…' : 'Sign and send'
          }}</Button>
          <Button variant="secondary" @click="editing = ''">Cancel</Button>
        </div>
      </template>
      <p v-if="error" class="mt-2 text-danger">{{ error }}</p>
      <p v-else-if="message" class="mt-2 text-muted-foreground">{{ message }}</p>
    </Card>

    <Card v-if="history.items.length === 0" class="p-6 text-sm text-muted-foreground">
      No configuration has been sent to this device.
    </Card>
    <Table v-else>
      <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
        <tr>
          <th class="px-4 py-2 font-medium">Revision</th>
          <th class="px-4 py-2 font-medium">Daemons</th>
          <th class="px-4 py-2 font-medium">Result</th>
          <th class="px-4 py-2 font-medium">Created</th>
          <th class="px-4 py-2 font-medium">Reported</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in history.items" :key="p.id" class="border-b border-border last:border-0 align-top">
          <td class="px-4 py-2 font-medium">{{ p.revision }}</td>
          <td class="px-4 py-2">{{ p.daemons.join(', ') }}</td>
          <td class="px-4 py-2">
            <Badge :tone="statusTone(p.status)">{{ words(p.status) }}</Badge>
            <p v-if="p.error" class="mt-1 text-xs text-danger">{{ p.error }}</p>
            <p v-if="p.kept_local_paths.length" class="mt-1 text-xs text-muted-foreground">
              kept local: {{ p.kept_local_paths.join(', ') }}
            </p>
          </td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(p.created_at) }}</td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(p.reported_at) }}</td>
        </tr>
      </tbody>
    </Table>
  </div>
</template>
