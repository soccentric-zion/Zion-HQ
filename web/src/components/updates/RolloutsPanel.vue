<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { api, ApiError } from '@/lib/api'
import { formatTime, statusTone, words } from '@/lib/format'
import { deviceTotal, parseStages, targetLabel } from '@/lib/rollout'
import type { Artifact, Rollout } from '@/lib/types'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Dialog from '@/components/ui/Dialog.vue'
import Input from '@/components/ui/Input.vue'
import Table from '@/components/ui/Table.vue'

const auth = useAuthStore()
const router = useRouter()
const rollouts = ref<Rollout[]>([])
const loading = ref(true)
const error = ref('')

const open = ref(false)
const artifacts = ref<Artifact[]>([])
const artifactId = ref('')
const group = ref('')
const stages = ref('10%, 50%, 100%')
const maxFailures = ref('1')
const timeoutMin = ref('120')
const creating = ref(false)
const createError = ref('')

const ready = computed(() => artifacts.value.filter((a) => a.state === 'ready'))

usePolling(async () => {
  try {
    rollouts.value = (await api.rollouts.list()).items
    error.value = ''
  } catch {
    error.value = 'Could not load rollouts.'
  } finally {
    loading.value = false
  }
})

async function openCreate() {
  createError.value = ''
  open.value = true
  try {
    artifacts.value = (await api.artifacts.list()).items
    artifactId.value = ready.value[0]?.id ?? ''
  } catch {
    createError.value = 'Could not load artifacts.'
  }
}

async function create() {
  creating.value = true
  createError.value = ''
  try {
    const rollout = await api.rollouts.create({
      artifact_id: artifactId.value,
      ...(group.value.trim()
        ? { target: 'device_group', group: group.value.trim() }
        : { target: 'all' }),
      stages: parseStages(stages.value),
      max_failures: Number(maxFailures.value),
      device_timeout_min: Number(timeoutMin.value),
    })
    router.push({ name: 'rollout-detail', params: { id: rollout.id } })
  } catch (e) {
    createError.value = e instanceof ApiError ? e.message : 'Could not create the rollout.'
  } finally {
    creating.value = false
  }
}
</script>

<template>
  <div>
    <div class="mb-4 flex items-center justify-between gap-4">
      <p class="text-sm text-muted-foreground">
        Each stage opens once the devices before it have confirmed the update. Failures stop the rollout.
      </p>
      <Button v-if="auth.hasRole('admin')" @click="openCreate">New rollout</Button>
    </div>

    <Card v-if="loading" class="p-6 text-sm text-muted-foreground">Loading…</Card>
    <Card v-else-if="error" class="p-6 text-sm text-danger">{{ error }}</Card>
    <Card v-else-if="rollouts.length === 0" class="p-6 text-sm text-muted-foreground">No rollouts yet.</Card>
    <Table v-else>
      <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
        <tr>
          <th class="px-4 py-2 font-medium">Version</th>
          <th class="px-4 py-2 font-medium">Target</th>
          <th class="px-4 py-2 font-medium">Status</th>
          <th class="px-4 py-2 font-medium">Stage</th>
          <th class="px-4 py-2 font-medium">Updated</th>
          <th class="px-4 py-2 font-medium">Failed</th>
          <th class="px-4 py-2 font-medium">Created</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in rollouts" :key="r.id" class="border-b border-border last:border-0 hover:bg-surface-muted">
          <td class="px-4 py-2">
            <RouterLink :to="{ name: 'rollout-detail', params: { id: r.id } }" class="font-medium">{{
              r.version
            }}</RouterLink>
          </td>
          <td class="px-4 py-2">{{ targetLabel(r) }}</td>
          <td class="px-4 py-2">
            <Badge :tone="statusTone(r.status)">{{
              r.status === 'pending' ? 'not started' : words(r.status)
            }}</Badge>
          </td>
          <td class="px-4 py-2 text-muted-foreground">{{ r.current_stage + 1 }} of {{ r.stages.length }}</td>
          <td class="px-4 py-2 text-muted-foreground">{{ r.counts.succeeded ?? 0 }} of {{ deviceTotal(r) }}</td>
          <td class="px-4 py-2 text-muted-foreground">{{ r.counts.failed ?? 0 }}</td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(r.created_at) }}</td>
        </tr>
      </tbody>
    </Table>

    <Dialog v-model:open="open">
      <h2 class="text-base font-semibold">New rollout</h2>
      <form class="mt-4 space-y-3 text-sm" @submit.prevent="create">
        <label class="block">
          Artifact
          <select v-model="artifactId" class="mt-1 h-9 w-full rounded-md border border-border bg-surface px-3 text-sm">
            <option v-if="ready.length === 0" value="">No verified artifact</option>
            <option v-for="a in ready" :key="a.id" :value="a.id">{{ a.version }} ({{ a.board }})</option>
          </select>
        </label>
        <label class="block">
          Only this group
          <Input v-model="group" class="mt-1" placeholder="Empty: every paired device of the board" />
        </label>
        <label class="block">
          Stages
          <Input v-model="stages" class="mt-1" />
          <span class="mt-1 block text-xs text-muted-foreground"
            >Group names or running percentages, ending in 100%. For example: canary, 25%, 100%</span
          >
        </label>
        <div class="grid grid-cols-2 gap-3">
          <label class="block">
            Halt after failures
            <Input v-model="maxFailures" inputmode="numeric" class="mt-1" />
          </label>
          <label class="block">
            Device timeout (minutes)
            <Input v-model="timeoutMin" inputmode="numeric" class="mt-1" />
          </label>
        </div>
        <p v-if="createError" class="text-danger">{{ createError }}</p>
        <div class="flex justify-end gap-2">
          <Button type="button" variant="secondary" @click="open = false">Cancel</Button>
          <Button :disabled="creating || !artifactId">{{ creating ? 'Creating…' : 'Create' }}</Button>
        </div>
      </form>
    </Dialog>
  </div>
</template>
