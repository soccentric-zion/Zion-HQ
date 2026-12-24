<script setup lang="ts">
import { ref } from 'vue'
import { api } from '@/lib/api'
import { formatTime, words } from '@/lib/format'
import type { DeviceEvent } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import Card from '@/components/ui/Card.vue'
import Table from '@/components/ui/Table.vue'

const props = defineProps<{ deviceId: string }>()
const events = ref<DeviceEvent[]>([])
const loading = ref(true)
const error = ref('')

usePolling(async () => {
  try {
    events.value = (await api.devices.events(props.deviceId)).items
    error.value = ''
  } catch {
    error.value = 'Could not load events.'
  } finally {
    loading.value = false
  }
}, 10000)
</script>

<template>
  <Card v-if="loading" class="p-6 text-sm text-muted-foreground">Loading…</Card>
  <Card v-else-if="error" class="p-6 text-sm text-danger">{{ error }}</Card>
  <Card v-else-if="events.length === 0" class="p-6 text-sm text-muted-foreground">
    The device has reported no events.
  </Card>
  <Table v-else>
    <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
      <tr>
        <th class="px-4 py-2 font-medium">Time</th>
        <th class="px-4 py-2 font-medium">Event</th>
        <th class="px-4 py-2 font-medium">Actor</th>
        <th class="px-4 py-2 font-medium">Details</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="e in events" :key="e.id" class="border-b border-border last:border-0 align-top">
        <td class="whitespace-nowrap px-4 py-2 text-muted-foreground">{{ formatTime(e.at) }}</td>
        <td class="px-4 py-2 font-medium">{{ words(e.kind) }}</td>
        <td class="px-4 py-2 text-muted-foreground">{{ e.actor || '—' }}</td>
        <td class="px-4 py-2 text-muted-foreground">
          <code v-if="Object.keys(e.detail).length" class="break-all text-xs">{{ JSON.stringify(e.detail) }}</code>
        </td>
      </tr>
    </tbody>
  </Table>
</template>
