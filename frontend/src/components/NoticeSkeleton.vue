<script setup>
defineProps({ tilt: { type: String, default: '0deg' } });
</script>

<template>
    <div class="skeleton" :style="{ '--tilt': tilt }" aria-hidden="true">
        <i></i><i></i><i></i><i></i><i></i><b></b>
    </div>
</template>
