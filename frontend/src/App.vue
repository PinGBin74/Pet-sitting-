<script setup>
import { nextTick, watch } from 'vue';
import { useRoute } from 'vue-router';
import AppHeader from '@/components/AppHeader.vue';
import SectionLinks from '@/components/SectionLinks.vue';

const route = useRoute();

// After moving to another page, a screen reader starts from the new content,
// not from where the old page had focus
let first = true;
watch(
    () => route.path,
    async () => {
        if (first) {
            first = false;
            return;
        }
        await nextTick();
        document.getElementById('main')?.focus({ preventScroll: true });
    },
);
</script>

<template>
    <a class="skip" href="#main">К содержанию</a>
    <template v-if="route.meta.bare">
        <RouterView />
    </template>
    <template v-else>
        <AppHeader />
        <RouterView />
        <SectionLinks class="tabbar" />
    </template>
</template>
