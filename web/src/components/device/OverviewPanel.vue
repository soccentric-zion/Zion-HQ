<script setup lang="ts">
import { computed, ref } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatTime } from '@/lib/format'
import type { Device, DeviceHealth } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Input from '@/components/ui/Input.vue'

const props = defineProps<{ device: Device }>()
const emit = defineEmits<{ updated: [Device] }>()
const auth = useAuthStore()

const health = ref<DeviceHealth | null>(null)
const healthError = ref('')
const editing = ref(false)
const group = ref('')
const groupError = ref('')

usePolling(async () => {
  try {
    health.value = (await api.devices.health(props.device.id)).items[0] ?? null
    healthError.value = ''
  } catch {
    healthError.value = 'Could not load health.'
  }
}, 15000)

// null is "the device has not reported this", shown as such.
const facts = computed(() => {
  const d = props.device
  return [
    ['Serial', d.serial],
    ['Board', d.board],
    ['Hardware revision', d.board_rev],
    ['Hostname', d.hostname],
    ['OS version', d.os_version],
    ['Suite version', d.suite_version],
    ['Agent version', d.agent_version],
    ['Boot count', d.boot_count],
    ['Last seen', d.last_seen_at && formatTime(d.last_seen_at)],
    ['Identity reported', d.identity_at && formatTime(d.identity_at)],
    ['Created', formatTime(d.created_at)],
  ] as const
})

function edit() {
  group.value = props.device.fleet_group ?? ''
  groupError.value = ''
  editing.value = true
}

async function saveGroup() {
  try {
    emit('updated', await api.devices.setGroup(props.device.id, group.value.trim() || null))
    editing.value = false
  } catch (e) {
    groupError.value = e instanceof ApiError ? e.message : 'Could not save the group.'
  }
}
</script>

<template>
  <div class="space-y-6">
    <Card class="grid grid-cols-2 gap-4 p-6 text-sm sm:grid-cols-3">
      <div v-for="[label, value] in facts" :key="label">
        <div class="text-muted-foreground">{{ label }}</div>
        <div class="mt-1 break-words">{{ value ?? '—' }}</div>
      </div>
      <div>
        <div class="text-muted-foreground">Update group</div>
        <form v-if="editing" class="mt-1 flex gap-2" @submit.prevent="saveGroup">
          <Input v-model="group" class="h-8" placeholder="none" aria-label="Update group" />
          <Button size="sm">Save</Button>
        </form>
        <div v-else class="mt-1 flex items-center gap-2">
          {{ device.fleet_group ?? '—' }}
          <Button v-if="auth.hasRole('operator')" size="sm" variant="ghost" @click="edit">Edit</Button>
        </div>
        <p v-if="groupError" class="mt-1 text-danger">{{ groupError }}</p>
      </div>
    </Card>

    <Card class="p-6 text-sm">
      <h3 class="text-sm font-semibold">Health</h3>
      <p v-if="healthError" class="mt-2 text-danger">{{ healthError }}</p>
      <p v-else-if="!health" class="mt-2 text-muted-foreground">No health report received yet.</p>
      <template v-else>
        <p class="mt-2">
          <span class="text-xl font-semibold">{{ Math.round(health.score) }}</span>
          <span class="text-muted-foreground"> of 100, reported {{ formatTime(health.at) }}</span>
        </p>
        <p class="mt-3" :class="health.degraded_units.length ? 'text-danger' : 'text-muted-foreground'">
          {{
            health.degraded_units.length
              ? `Degraded: ${health.degraded_units.join(', ')}`
              : 'No degraded units.'
          }}
        </p>
        <dl v-if="Object.keys(health.factors).length" class="mt-3 grid grid-cols-2 gap-4 sm:grid-cols-3">
          <div v-for="(value, name) in health.factors" :key="name">
            <dt class="text-muted-foreground">{{ name }}</dt>
            <dd class="mt-1">{{ value.toLocaleString() }}</dd>
          </div>
        </dl>
      </template>
    </Card>
  </div>
</template>
