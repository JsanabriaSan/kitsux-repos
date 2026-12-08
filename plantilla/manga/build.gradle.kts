// Plantilla de extension de MANGA para KitsuX.
// Renombra: namespace, applicationId y el paquete de la carpeta java/.
plugins {
    id("com.android.application")
    kotlin("android")
}

android {
    // Tiene que coincidir con el paquete del .kt
    namespace = "com.ejemplo.ext.miorigen"
    compileSdk = 35

    defaultConfig {
        // MangaExtensionLoader hace `packageName + ".MiOrigenSource"` porque la
        // clase del manifest empieza por punto: applicationId == paquete Kotlin.
        applicationId = "com.ejemplo.ext.miorigen"
        minSdk = 26
        targetSdk = 34

        // Subelo en CADA publicacion: la app solo ofrece actualizacion si el
        // versionCode del indice es mayor que el instalado.
        versionCode = 1

        // libVersion = versionName.substringBeforeLast('.') = "1.5"
        // MangaExtensionLoader solo acepta 1.4 .. 1.6. Fuera de ahi se descarta
        // en silencio (solo un warn en logcat).
        versionName = "1.5.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    // compileOnly, NUNCA implementation: estas clases las aporta KitsuX en
    // runtime via ChildFirstPathClassLoader. Empaquetarlas duplica tipos.
    compileOnly(projects.sourceApi)
    compileOnly(projects.core.common)
}
