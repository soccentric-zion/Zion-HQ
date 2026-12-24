<script setup lang="ts">
import { computed, ref } from 'vue'
import { api, ApiError } from '@/lib/api'
import { formatBytes, formatTime, statusTone } from '@/lib/format'
import type { Artifact, Board } from '@/lib/types'
import { putFile } from '@/lib/upload'
import { usePolling } from '@/lib/usePolling'
import { useAuthStore } from '@/stores/auth'
import Badge from '@/components/ui/Badge.vue'
import Button from '@/components/ui/Button.vue'
import Card from '@/components/ui/Card.vue'
import Dialog from '@/components/ui/Dialog.vue'
import Input from '@/components/ui/Input.vue'
import Table from '@/components/ui/Table.vue'

const auth = useAuthStore()
const artifacts = ref<Artifact[]>([])
const loading = ref(true)
const error = ref('')
const actionError = ref('')

const open = ref(false)
const file = ref<File | null>(null)
const version = ref('')
const board = ref<Board>('kv260')
const sha256 = ref('')
const progress = ref<number | null>(null)
const uploadError = ref('')
const toDelete = ref<Artifact | null>(null)

const complete = computed(
  () => file.value && version.value.trim() && /^[0-9a-f]{64}$/i.test(sha256.value.trim()),
)

async function load() {
  try {
    artifacts.value = (await api.artifacts.list()).items
    error.value = ''
  } catch {
    error.value = 'Could not load artifacts.'
  } finally {
    loading.value = false
  }
}
usePolling(load)

async function upload() {
  if (!file.value || !complete.value) return
  uploadError.value = ''
  progress.value = 0
  let created = ''
  try {
    const { artifact, upload_url } = await api.artifacts.create({
      version: version.value.trim(),
      board: board.value,
      filename: file.value.name,
      size_bytes: file.value.size,
      sha256: sha256.value.trim(),
    })
    created = artifact.id
    await putFile(upload_url, file.value, (p) => (progress.value = p))
    await api.artifacts.complete(artifact.id)
    open.value = false
    file.value = null
    version.value = ''
    sha256.value = ''
  } catch (e) {
    uploadError.value = e instanceof Error ? e.message : 'Upload failed.'
    // Otherwise the half-made artifact blocks a second try of this version.
    if (created) await api.artifacts.remove(created).catch(() => {})
  } finally {
    progress.value = null
    await load()
  }
}

async function remove() {
  if (!toDelete.value) return
  actionError.value = ''
  try {
    await api.artifacts.remove(toDelete.value.id)
  } catch (e) {
    actionError.value = e instanceof ApiError ? e.message : 'Could not delete the artifact.'
  }
  toDelete.value = null
  await load()
}
</script>

<template>
  <div>
    <div class="mb-4 flex items-center justify-between gap-4">
      <p class="text-sm text-muted-foreground">
        Signed .swu packages. HQ checks the SHA-256 and version of each before it can be rolled out.
      </p>
      <Button v-if="auth.hasRole('admin')" @click="open = true">Upload artifact</Button>
    </div>
    <p v-if="actionError" class="mb-2 text-sm text-danger">{{ actionError }}</p>

    <Card v-if="loading" class="p-6 text-sm text-muted-foreground">Loading…</Card>
    <Card v-else-if="error" class="p-6 text-sm text-danger">{{ error }}</Card>
    <Card v-else-if="artifacts.length === 0" class="p-6 text-sm text-muted-foreground">
      No artifacts uploaded yet.
    </Card>
    <Table v-else>
      <thead class="border-b border-border bg-surface-muted text-xs uppercase text-muted-foreground">
        <tr>
          <th class="px-4 py-2 font-medium">Version</th>
          <th class="px-4 py-2 font-medium">Board</th>
          <th class="px-4 py-2 font-medium">State</th>
          <th class="px-4 py-2 font-medium">File</th>
          <th class="px-4 py-2 font-medium">Uploaded</th>
          <th class="px-4 py-2 font-medium"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="a in artifacts" :key="a.id" class="border-b border-border last:border-0 align-top">
          <td class="px-4 py-2 font-medium">{{ a.version }}</td>
          <td class="px-4 py-2">{{ a.board }}</td>
          <td class="px-4 py-2">
            <Badge :tone="statusTone(a.state)">{{ a.state }}</Badge>
            <p v-if="a.error" class="mt-1 text-xs text-danger">{{ a.error }}</p>
          </td>
          <td class="px-4 py-2 text-muted-foreground">
            {{ a.filename }} ({{ formatBytes(a.size_bytes) }})
            <code class="block text-xs" :title="a.sha256">sha256 {{ a.sha256.slice(0, 16) }}…</code>
          </td>
          <td class="px-4 py-2 text-muted-foreground">{{ formatTime(a.created_at) }}</td>
          <td class="px-4 py-2 text-right">
            <Button v-if="auth.hasRole('admin')" size="sm" variant="secondary" @click="toDelete = a"
              >Delete</Button
            >
          </td>
        </tr>
      </tbody>
    </Table>

    <Dialog :open="open" @update:open="(v) => progress === null && (open = v)">
      <h2 class="text-base font-semibold">Upload artifact</h2>
      <form class="mt-4 space-y-3 text-sm" @submit.prevent="upload">
        <label class="block">
          Package (.swu)
          <input
            type="file"
            accept=".swu"
            class="mt-1 block w-full text-sm"
            @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null"
          />
        </label>
        <label class="block">
          Version, as in the package
          <Input v-model="version" class="mt-1" />
        </label>
        <label class="block">
          Board
          <select v-model="board" class="mt-1 h-9 w-full rounded-md border border-border bg-surface px-3 text-sm">
            <option value="kv260">KV260</option>
            <option value="kr260">KR260</option>
          </select>
        </label>
        <label class="block">
          SHA-256 from the build
          <Input v-model="sha256" class="mt-1 font-mono text-xs" />
        </label>
        <p v-if="uploadError" class="text-danger">{{ uploadError }}</p>
        <div class="flex items-center justify-end gap-2">
          <span v-if="progress !== null" class="mr-auto text-muted-foreground" role="status"
            >Uploading… {{ progress }}%</span
          >
          <Button type="button" variant="secondary" :disabled="progress !== null" @click="open = false"
            >Cancel</Button
          >
          <Button :disabled="!complete || progress !== null">Upload</Button>
        </div>
      </form>
    </Dialog>

    <Dialog :open="toDelete !== null" @update:open="(v) => !v && (toDelete = null)">
      <h2 class="text-base font-semibold">Delete {{ toDelete?.version }} for {{ toDelete?.board }}?</h2>
      <p class="mt-2 text-sm text-muted-foreground">The stored package is removed.</p>
      <div class="mt-4 flex justify-end gap-2">
        <Button variant="secondary" @click="toDelete = null">Cancel</Button>
        <Button variant="destructive" @click="remove">Delete</Button>
      </div>
    </Dialog>
  </div>
</template>
