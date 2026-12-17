<script setup>
// Sign-in and registration: the form on the whitewash, the wall beside it
import logo from '@/assets/logo.svg';
</script>

<template>
    <div class="login">
        <main id="main" tabindex="-1">
            <RouterLink class="logo" :to="{ name: 'search' }">
                <img class="logo-img" :src="logo" alt="Передержка рядом" /><small>Омск</small>
            </RouterLink>
            <slot />
        </main>
        <aside class="side" aria-label="О сервисе">
            <div class="side-board">
                <div class="notice first" style="--tilt: -1.5deg; padding-bottom: 24px">
                    <p class="notice-title">Уезжаете?</p>
                    <p class="hand" style="margin: 10px 0 0">
                        Оставьте кота или собаку у соседа, проверенного модератором. Он пришлёт
                        фото, а вы — отзыв.
                    </p>
                </div>
                <div class="notice" style="--tilt: 1.2deg; --tape: 4deg" aria-hidden="true">
                    <h3>Объявление рядом</h3>
                    <div class="price"><b>1&nbsp;000&nbsp;₽</b> за ночь</div>
                    <div class="tabs">
                        <span>Попросить<br />место</span><span class="torn"></span
                        ><span>Попросить<br />место</span>
                    </div>
                </div>
                <div
                    class="notice"
                    style="--tilt: -0.7deg; --tape: -5deg; margin-top: 22px"
                    aria-hidden="true"
                >
                    <h3>И ещё одно</h3>
                    <div class="price"><b>900&nbsp;₽</b> за ночь</div>
                    <div class="tabs">
                        <span class="torn"></span><span>Попросить<br />место</span>
                    </div>
                </div>
            </div>
        </aside>
    </div>
</template>
