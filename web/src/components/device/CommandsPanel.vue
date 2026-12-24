<script setup lang="ts">
import { ref } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatTime, statusTone } from '@/lib/format'
import type { DeviceCommand } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Table from '@/components/ui/Table.vue'

const props = defineProps<{ deviceId: string }>()
const auth = useAuthStore()
const commands = ref<DeviceCommand[]>([])
const loading = ref(true)
const error = ref('')
const actionError = ref('')

const KINDS: Record<DeviceCommand['kind'], string> = {
  take_backup_now: 'Take backup',
  restore: 'Restore backup',
  factory_reset: 'Factory reset',
  apply_update: 'Apply update',
}

async function load() {
  try {
    commands.value = (await api.devices.commands(props.deviceId)).items
    error.value = ''
  } catch {
    error.value = 'Could not load commands.'
  } finally {
    loading.value = false
  }
}
usePolling(load)

async function cancel(id: string) {
  actionError.value = ''
  try {
    await api.devices.cancelCommand(props.deviceId, id)
  } catch (e) {
    actionError.value = e instanceof ApiError ? e.message : 'Could not cancel the command.'
  }
  await load()
}
</script>

<template>
  <Card v-if="loading" class="p-6 text-sm text-muted-foreground">Loading…</Card>
  <Card v-else-if="error" class="p-6 text-sm text-danger">{{ error }}</Card>
  <Card v-else-if="commands.length === 0" class="p-6 text-sm text-muted-foreground">
    No commands sent to this device yet.
  </Card>
  <div v-else>
    <p v-if="actionError" class="mb-2 text-sm text-danger">{{ actionError }}</p>
    <Table>
      <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
        <tr>
          <th class="px-4 py-2 font-medium">Requested</th>
          <th class="px-4 py-2 font-medium">Command</th>
          <th class="px-4 py-2 font-medium">Status</th>
          <th class="px-4 py-2 font-medium">Delivered</th>
          <th class="px-4 py-2 font-medium">Answered</th>
          <th class="px-4 py-2 font-medium"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in commands" :key="c.command_id" class="border-b border-border last:border-0 align-top">
          <td class="whitespace-nowrap px-4 py-2 text-muted-foreground">{{ formatTime(c.created_at) }}</td>
          <td class="px-4 py-2 font-medium">{{ KINDS[c.kind] }}</td>
          <td class="px-4 py-2">
            <Badge :tone="statusTone(c.status)">{{ c.status === 'pending' ? 'queued' : c.status }}</Badge>
            <p v-if="c.error" class="mt-1 text-xs text-danger">{{ c.error }}</p>
            <p v-else-if="c.status === 'pending' && c.expires_at" class="mt-1 text-xs text-muted-foreground">
              until {{ formatTime(c.expires_at) }}
            </p>
          </td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(c.delivered_at) }}</td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(c.acked_at) }}</td>
          <td class="px-4 py-2 text-right">
            <Button
              v-if="auth.hasRole('operator') && c.status === 'pending' && c.kind !== 'apply_update'"
              size="sm"
              variant="secondary"
              @click="cancel(c.command_id)"
              >Cancel</Button
            >
          </td>
        </tr>
      </tbody>
    </Table>
  </div>
</template>
