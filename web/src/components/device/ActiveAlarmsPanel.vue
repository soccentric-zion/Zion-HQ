<script setup lang="ts">
import { ref } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatTime, type Tone } from '@/lib/format'
import type { ReportedAlarm, RuleAlarm } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'

const props = defineProps<{ deviceId: string }>()
const auth = useAuthStore()

const reported = ref<ReportedAlarm[]>([])
const fromRules = ref<RuleAlarm[]>([])
const loading = ref(true)
const error = ref('')

function tone(severity: string): Tone {
  return severity === 'critical' || severity === 'major'
    ? 'danger'
    : severity === 'minor' || severity === 'warning'
      ? 'warning'
      : 'neutral'
}

async function load() {
  try {
    const [r, a] = await Promise.all([
      api.alarms.listReported(props.deviceId),
      api.alarms.listFromRules(props.deviceId),
    ])
    reported.value = r.items
    fromRules.value = a.items
    error.value = ''
  } catch {
    error.value = 'Could not load alarms.'
  } finally {
    loading.value = false
  }
}
usePolling(load, 10000)

async function act(action: (id: string) => Promise<unknown>, id: string) {
  try {
    await action(id)
    await load()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : 'Action failed.'
  }
}
</script>

<template>
  <div>
    <p v-if="error" class="mb-2 text-sm text-danger">{{ error }}</p>
    <p v-if="loading" class="text-sm text-muted-foreground">Loading…</p>
    <div v-else class="grid grid-cols-1 gap-6 lg:grid-cols-2">
      <div>
        <h3 class="mb-2 text-sm font-semibold">Device alarms</h3>
        <Card v-if="reported.length === 0" class="p-4 text-sm text-muted-foreground"
          >The device has reported no alarms.</Card
        >
        <div v-else class="space-y-2">
          <Card v-for="a in reported" :key="a.id" class="p-3">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Badge :tone="a.resolved_at ? 'neutral' : tone(a.severity)">{{ a.severity }}</Badge>
                <span class="text-sm font-medium">{{ a.name }}</span>
              </div>
              <span class="text-xs text-muted-foreground">{{ formatTime(a.triggered_at) }}</span>
            </div>
            <p v-if="a.text" class="mt-1 text-sm text-muted-foreground">{{ a.text }}</p>
            <p class="mt-1 text-xs text-muted-foreground">
              {{ a.owner ? `${a.owner} · ` : ''
              }}{{ a.resolved_at ? `Cleared ${formatTime(a.resolved_at)}` : 'Active' }}
            </p>
          </Card>
        </div>
      </div>
      <div>
        <h3 class="mb-2 text-sm font-semibold">Alarms from HQ rules</h3>
        <Card v-if="fromRules.length === 0" class="p-4 text-sm text-muted-foreground"
          >No alarm rule has matched.</Card
        >
        <div v-else class="space-y-2">
          <Card v-for="a in fromRules" :key="a.id" class="p-3">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <Badge
                  :tone="a.state === 'active' ? 'danger' : a.state === 'acknowledged' ? 'warning' : 'neutral'"
                  >{{ a.state }}</Badge
                >
                <span class="text-sm font-medium">{{ a.rule_name }}</span>
              </div>
              <div v-if="auth.hasRole('operator') && a.state !== 'resolved'" class="flex gap-2">
                <Button
                  v-if="a.state === 'active'"
                  size="sm"
                  variant="secondary"
                  @click="act(api.alarms.acknowledge, a.id)"
                  >Acknowledge</Button
                >
                <Button size="sm" variant="secondary" @click="act(api.alarms.resolve, a.id)">Resolve</Button>
              </div>
            </div>
            <p class="mt-1 text-xs text-muted-foreground">
              {{ a.fault_code ? `Fault ${a.fault_code} · ` : '' }}{{ formatTime(a.triggered_at) }}
            </p>
          </Card>
        </div>
      </div>
    </div>
  </div>
</template>
