// ytletöltő – androidos alkalmazás. A program (ytletolto_v-00N.py + .html) a tároló gyökeréből
// kerül bele; a Python, a QuickJS és az ffmpeg kész androidos csomagként (Maven Central) jön.
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// Melyik processzorfajtákra készüljön: telefonra arm, az emulátoros próbához x86_64 (-Pabik=x86_64).
val abik = (providers.gradleProperty("abik").orNull ?: "arm64-v8a,armeabi-v7a").split(",")
val kulcstar: String? = System.getenv("YTL_KULCSTAR")

android {
    namespace = "io.github.csakreg417.ytletolto"
    compileSdk = 36   // a mellékelt csomagok ennyit kérnek; a célverzió (targetSdk) ettől független

    defaultConfig {
        applicationId = "io.github.csakreg417.ytletolto"
        minSdk = 24
        // 34: a 35-ös cél a háttérben futó letöltést napi 6 órára korlátozná (dataSync szolgáltatás).
        targetSdk = 34
        versionCode = 5
        versionName = "v-005"
        ndk { abiFilters += abik }
    }

    signingConfigs {
        create("kiadas") {
            if (kulcstar != null) {
                storeFile = file(kulcstar)
                storePassword = System.getenv("YTL_KULCSTAR_JELSZO")
                keyAlias = System.getenv("YTL_KULCS_NEV")
                keyPassword = System.getenv("YTL_KULCS_JELSZO") ?: System.getenv("YTL_KULCSTAR_JELSZO")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (kulcstar != null) "kiadas" else "debug")
        }
    }

    packaging {
        jniLibs {
            // A mellékelt programok (libpython.so, libffmpeg.so…) fájlként kellenek a telefonon,
            // mert futtatni csak a telepített natív könyvtárak mappájából lehet.
            useLegacyPackaging = true
            // Már csupaszítva érkeznek; újabb csupaszítás elrontaná őket.
            keepDebugSymbols += "**/*.so"
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }

    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("prog-assets"))

    lint {
        checkReleaseBuilds = false
        abortOnError = false
    }
}

// A program és a felület a tároló gyökeréből: assets/prog/
val progMasol = tasks.register<Copy>("progMasol") {
    from(rootProject.projectDir.parentFile) {
        include("ytletolto_v-*.py", "ytletolto_v-*.html")
    }
    into(layout.buildDirectory.dir("prog-assets/prog"))
}
tasks.named("preBuild") { dependsOn(progMasol) }

dependencies {
    // Csak natív csomagok, kód nincs bennük: Python 3.14 + QuickJS + yt-dlp, illetve ffmpeg + ffprobe.
    // A csomagok által behúzott AndroidX-könyvtárak nem kellenek (az alkalmazás nem használja őket).
    implementation("io.github.deniscerri:ytdlnis_packages.python:3.14.10") { isTransitive = false }
    implementation("io.github.deniscerri:ytdlnis_packages.ffmpeg:9.0.2") { isTransitive = false }
}
